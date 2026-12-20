"""Formula interpreter tests: the expression language for ability maxima.

The grammar, the evaluation semantics (true division, MOD via statmod, the
closed variable set), and every rejection case. The integration side - how
Ability resolves and floors a formula, the file boundary, and the dialog -
lives in test_character_rules.py / test_sheetfile.py / test_dialogs.py.
"""
import pytest

from formula import FormulaError, evaluate, looks_like_formula, parse_formula

# a blank-ish resolver: the six scores at 10, PRO at 0. Tests that need
# other values pass their own resolver.
BLANK = dict.fromkeys(('STR', 'DEX', 'CON', 'INT', 'WIS', 'CHA'), 10)
BLANK['PRO'] = 0

def ev(text, values=None):
    table = BLANK if values is None else values
    return evaluate(parse_formula(text), table.__getitem__)

# --- order of operations and parentheses -------------------------------------------

@pytest.mark.parametrize('text,expected',[
    ('2+3*4', 14),          # multiplication binds tighter than addition
    ('2*3+4', 10),
    ('(2+3)*4', 20),        # parentheses override
    ('2+3*4-6/3', 12),      # a mixed chain: 2 + 12 - 2
    ('10-2-3', 5),          # subtraction is left-associative
    ('100/10/2', 5),        # ...and so is division
    ('10-2*3', 4),
    ('((3+1))*2', 8),
    ('2*(3+4)', 14),
])
def test_order_of_operations(text, expected):
    assert ev(text) == expected

@pytest.mark.parametrize('text,expected',[
    ('-3+5', 2),
    ('+3', 3),
    ('--3', 3),             # double negation
    ('2*-3', -6),
    ('-(2+3)', -5),
    ('3--2', 5),
])
def test_unary_signs(text, expected):
    assert ev(text) == expected

# --- min / max ----------------------------------------------------------------------

@pytest.mark.parametrize('text,expected',[
    ('min(3,5)', 3),
    ('max(3,5)', 5),
    ('min(1,2,0)', 0),      # variadic
    ('max(1,2,0)', 2),
    ('max(min(2,3),10)', 10),  # nesting
    ('min(max(1,9),5)', 5),
])
def test_min_and_max(text, expected):
    assert ev(text) == expected

@pytest.mark.parametrize('text',[
    'min(3)',      # a single argument is meaningless - caught, not evaluated
    'max()',       # no arguments
    'min(1,)',     # trailing comma
    'min(1,2',     # unclosed
])
def test_min_max_arity_is_enforced(text):
    with pytest.raises(FormulaError):
        parse_formula(text)

# --- MOD and the closed variable set -------------------------------------------------

@pytest.mark.parametrize('text,expected',[
    ('mod(16)', 3),         # statmod: (16-10)//2
    ('mod(10)', 0),
    ('mod(8)', -1),
    ('mod(STR)', 0),        # the resolver's STR is 10 in BLANK
])
def test_mod_is_the_ability_modifier(text, expected):
    assert ev(text) == expected

def test_mod_arity_is_exactly_one():
    with pytest.raises(FormulaError):
        parse_formula('mod(1,2)')
    with pytest.raises(FormulaError):
        parse_formula('mod()')

def test_variables_resolve_from_the_character_values():
    # the user-facing example: STR 16 + DEX 8/2 + max(CON 12+5, PRO 5+2) = 37
    values = {'STR': 16, 'DEX': 8, 'CON': 12, 'INT': 10, 'WIS': 8, 'CHA': 7, 'PRO': 5}
    assert ev('STR+DEX/2+max(CON+5,PRO+2)', values) == 37
    assert ev('STR', values) == 16
    assert ev('PRO', values) == 5

def test_identifiers_are_case_insensitive():
    assert ev('str+pro') == ev('STR+PRO')
    assert ev('MIN(16,mod(8))') == -1
    assert ev('MoD(16)') == 3

def test_unknown_names_are_rejected():
    for text in ('FOO+1', 'STR+HIT', 'MAXHP', 'Perception+1'):
        with pytest.raises(FormulaError):
            parse_formula(text)

def test_function_names_must_be_called():
    with pytest.raises(FormulaError):
        parse_formula('min+1')
    with pytest.raises(FormulaError):
        parse_formula('mod')

# --- numbers and division -------------------------------------------------------------

def test_division_is_true_division():
    assert ev('7/2') == 3.5
    assert ev('10/4*2') == 5

@pytest.mark.parametrize('text,expected',[
    ('2.5+0.5', 3),
    ('007', 7),
    ('.5+1', 1.5),
])
def test_number_literals(text, expected):
    assert ev(text) == expected

def test_division_by_zero_raises_at_evaluation():
    # undecidable at parse time (the divisor can be a variable), so it surfaces
    # during evaluation: the ability layer lands it at 0 uses
    with pytest.raises(ZeroDivisionError):
        ev('5/(2-2)')
    with pytest.raises(ZeroDivisionError):
        ev('1/0')

# --- syntax errors ---------------------------------------------------------------------

@pytest.mark.parametrize('text',[
    '',            # empty
    '   ',         # whitespace only
    '2+',          # missing operand
    '*2',          # missing operand
    '(2',          # unclosed paren
    '2)',          # stray close
    '2 3',         # two values in a row
    'STR STR',
    '2 @ 3',       # unexpected character
    'min(STR,)',
    'STR+(2*3',
    '1..2',        # malformed number
    'mod(STR',
])
def test_syntax_errors_are_rejected(text):
    with pytest.raises(FormulaError):
        parse_formula(text)

def test_deeply_nested_expressions_are_rejected_not_crashed():
    # a hand-edited sheet of nested parens must raise FormulaError at the boundary,
    # not RecursionError deep in the parser
    text = '(' * 200 + '1' + ')' * 200
    with pytest.raises(FormulaError):
        parse_formula(text)

def test_whitespace_is_free_form():
    assert ev('  2  +  3 * 4 ') == 14
    assert ev('min( 1 , 2 )') == 1

# --- looks_like_formula: the disambiguation rule ---------------------------------------

@pytest.mark.parametrize('text',[
    '', 'STR', 'PRO', 'Perception', '3', '16', 'Athletics', 'max',  # no formula characters
])
def test_plain_max_values_do_not_look_like_formulas(text):
    assert looks_like_formula(text) is False

@pytest.mark.parametrize('text',[
    'STR+1', 'min(STR,CHA)', '(2)', 'STR-1', '2*3', '1/2', 'A,B', 'mod(16)',
])
def test_formula_characters_commit_to_formula_reading(text):
    assert looks_like_formula(text) is True

# --- the AST is a plain comparable tuple tree ------------------------------------------

def test_the_ast_shape_is_pinned():
    assert parse_formula('1+2*3') == ('bin', '+', ('num', 1), ('bin', '*', ('num', 2), ('num', 3)))
    assert parse_formula('min(STR,2)') == ('call', 'MIN', [('var', 'STR'), ('num', 2)])
    assert parse_formula('-STR') == ('neg', ('var', 'STR'))
