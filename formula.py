"""The formula interpreter for ability maxima.

A Maximum Uses may be a formula - 'min(MOD(STR),MOD(CHA))',
'STR+DEX/2+max(CON+5,PRO+2)' - evaluated against the character's live stats
every cascade, so a Grit-style pool tracks ability changes for free. The
language is deliberately tiny and closed:

  expression := term { ("+" | "-") term }
  term       := unary { ("*" | "/") unary }
  unary      := ["+" | "-"] primary
  primary    := NUMBER | NAME | FUNC | "(" expression ")"
  FUNC       := ("min" | "max") "(" expression { "," expression } ")"   (2+ args)
              | "mod" "(" expression ")"                                 (exactly 1)

  - NAMES are the six ability scores and PRO, case-insensitive, and their
    current values (the cstats entries: the six scores with item/feature
    bonuses folded in, and PRO). Inside a formula a score name is the SCORE
    (STR = 16); the bare-name Maximum Uses form keeps its historical meaning
    (the modifier) - the two never mix, because a string only takes the
    formula path when it carries formula characters (looks_like_formula).
  - MOD(X) is the ability modifier, statmod(X) - the same (X-10)//2 the rest
    of the sheet uses.
  - Division is true division (7/2 = 3.5); rounding is the caller's business
    (Ability floors the final result at 0 - pool semantics).
  - min/max take two or more arguments, mod exactly one; everything is
    case-insensitive; nesting is capped (a hand-edited sheet of parentheses
    must raise FormulaError, not RecursionError).

Errors raise FormulaError (a ValueError) naming the problem; division by zero
is value-dependent and so surfaces from evaluate() as ZeroDivisionError. This
module is pure - no sheet state, no Qt - and owns the single definition of the
language: the TOML reader validates against it (loud SheetError), the ability
dialog validates against it (warning), and Ability evaluates it. Never eval():
the parser is hand-written, like everything in this codebase.
"""
from utilities import ABILITY_SCORES, statmod

#the characters that commit a Maximum Uses string to formula interpretation:
#a string containing none of them keeps the historical name/literal resolution
#unchanged (a bare 'STR', a skill name, an integer, '' - never a formula)
FORMULA_CHARS = '+-*/(),'

#the closed variable set: the six scores plus PRO. Skill names are deliberately
#not formula variables in v1 (the bare-name form still resolves them, and an
#exact skill-name match always wins over formula reading - see Ability)
FORMULA_VARIABLES = (*ABILITY_SCORES, 'PRO')

FORMULA_FUNCTIONS = ('MIN', 'MAX', 'MOD')

#nesting cap: generous for any real table formula, and it turns a pathological
#hand-edited sheet into a named FormulaError instead of a RecursionError
MAX_FORMULA_DEPTH = 64

class FormulaError(ValueError):
    #a malformed formula: syntax, unknown name, wrong arity, or too deep. The
    #callers turn it into a SheetError (file boundary) or a dialog warning
    pass

def looks_like_formula(text):
    #the disambiguation rule: any formula character commits the string to
    #formula reading. A string without them is a literal count or a name,
    #exactly as before this module existed
    return any(ch in text for ch in FORMULA_CHARS)

# --- tokenizer ------------------------------------------------------------------------

def _tokenize(text):
    #tokens: ('num', value) | ('id', NAME) | (op, op) for the six operator
    #characters | ('end', ''). Numbers are integers or decimals ('.5' and '7'
    #and '2.5'); names run letters/digits/underscore. Position is tracked so
    #every error can point at the offending character
    tokens=[]
    i=0
    n=len(text)
    while i<n:
        ch=text[i]
        if ch.isspace():
            i+=1
            continue
        if ch.isdigit() or (ch=='.' and i+1<n and text[i+1].isdigit()):
            j=i
            while j<n and text[j].isdigit(): j+=1
            if j<n and text[j]=='.':
                j+=1
                while j<n and text[j].isdigit(): j+=1
            literal=text[i:j]
            tokens.append(('num', float(literal) if '.' in literal else int(literal)))
            i=j
            continue
        if ch.isalpha():
            j=i
            while j<n and (text[j].isalnum() or text[j]=='_'): j+=1
            tokens.append(('id', text[i:j].upper()))
            i=j
            continue
        if ch in FORMULA_CHARS:
            tokens.append((ch, ch))
            i+=1
            continue
        raise FormulaError(f'unexpected character {ch!r} at position {i+1}')
    tokens.append(('end', ''))
    return tokens

# --- parser -----------------------------------------------------------------------------

class _Parser:
    #recursive descent, one function per grammar level. The depth counter guards
    #unary and paren nesting (the two recursive paths; expression/term are loops)
    def __init__(self, tokens):
        self.tokens=tokens
        self.pos=0
        self.depth=0
    def peek(self):
        return self.tokens[self.pos]
    def advance(self):
        token=self.tokens[self.pos]
        self.pos+=1
        return token
    def describe(self, token):
        kind, value = token
        if kind=='end': return 'end of expression'
        if kind=='num': return str(value)
        return value
    def enter(self):
        self.depth+=1
        if self.depth>MAX_FORMULA_DEPTH:
            raise FormulaError(f'expression is too deeply nested (limit {MAX_FORMULA_DEPTH})')
    def leave(self):
        self.depth-=1
    def parse(self):
        node=self.expression()
        if self.peek()[0]!='end':
            raise FormulaError(f'unexpected {self.describe(self.peek())} after a complete expression')
        return node
    def expression(self):
        node=self.term()
        while self.peek()[0] in ('+','-'):
            op=self.advance()[0]
            node=('bin', op, node, self.term())
        return node
    def term(self):
        node=self.unary()
        while self.peek()[0] in ('*','/'):
            op=self.advance()[0]
            node=('bin', op, node, self.unary())
        return node
    def unary(self):
        self.enter()
        try:
            if self.peek()[0] in ('+','-'):
                op=self.advance()[0]
                node=self.unary()
                return ('neg', node) if op=='-' else node
            return self.primary()
        finally:
            self.leave()
    def primary(self):
        kind, value = self.advance()
        if kind=='num': return ('num', value)
        if kind=='id':
            if value in FORMULA_FUNCTIONS:
                return self.call(value)
            if value in FORMULA_VARIABLES: return ('var', value)
            raise FormulaError(f'unknown name {value!r} (valid names: {", ".join(FORMULA_VARIABLES)})')
        if kind=='(':
            self.enter()
            try:
                node=self.expression()
                if self.peek()[0]!=')':
                    raise FormulaError('missing ")"')
                self.advance()
                return node
            finally:
                self.leave()
        raise FormulaError(f'expected a number, a name, or "(", got {self.describe((kind, value))}')
    def call(self, name):
        #a function name must be followed by '(' and the right arity of arguments
        if self.peek()[0]!='(':
            raise FormulaError(f'{name.title()} is a function: write {name.lower()}(...)')
        self.advance()
        args=[self.expression()]
        while self.peek()[0]==',':
            self.advance()
            args.append(self.expression())
        if self.peek()[0]!=')':
            raise FormulaError(f'missing ")" after the arguments of {name.lower()}(...)')
        self.advance()
        if name=='MOD' and len(args)!=1:
            raise FormulaError(f'mod takes exactly one argument, got {len(args)}')
        if name in ('MIN','MAX') and len(args)<2:
            raise FormulaError(f'{name.lower()} takes at least two arguments, got {len(args)}')
        return ('call', name, args)

def parse_formula(text):
    #text -> the AST (plain comparable tuples: ('num', v) | ('var', name) |
    #('neg', e) | ('bin', op, l, r) | ('call', name, args)). Raises FormulaError
    #on anything malformed - the TOML boundary and the ability dialog validate
    #with this same call, so a formula can never reach the sheet unread
    return _Parser(_tokenize(text)).parse()

# --- evaluator --------------------------------------------------------------------------

def evaluate(node, resolver):
    #the AST plus a resolver (name -> current value) -> an exact number. Pure:
    #no rounding, no state - division is true division, and a zero divisor
    #raises ZeroDivisionError (the caller decides the landing). MOD resolves
    #through statmod, the sheet's one modifier rule
    kind=node[0]
    if kind=='num': return node[1]
    if kind=='var': return resolver(node[1])
    if kind=='neg': return -evaluate(node[1], resolver)
    if kind=='bin':
        left=evaluate(node[2], resolver)
        right=evaluate(node[3], resolver)
        op=node[1]
        if op=='+': return left+right
        if op=='-': return left-right
        if op=='*': return left*right
        return left/right
    args=[evaluate(arg, resolver) for arg in node[2]]
    func=node[1]
    if func=='MIN': return min(args)
    if func=='MAX': return max(args)
    return statmod(args[0]) #MOD
