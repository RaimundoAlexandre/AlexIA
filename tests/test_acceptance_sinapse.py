import math
import re
import statistics
import unittest
from collections import Counter
from fractions import Fraction

from scripts.acceptance.ledger import validate_manifest
from scripts.acceptance.sinapse_cases import build_cases, check_answer, DISTRIBUTION


class SinapseCorpusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = build_cases()

    def test_count_uniqueness_and_reproducibility(self):
        self.assertEqual(len(self.cases), 2500)
        self.assertEqual(Counter(c['scenario'] for c in self.cases), DISTRIBUTION)
        self.assertEqual(len({c['inputs']['question'] for c in self.cases}), 2500)
        self.assertEqual(self.cases, build_cases())
        self.assertNotEqual(validate_manifest(self.cases), validate_manifest(build_cases(42)))

    def test_numeric_expectations_cross_checked(self):
        for case in self.cases:
            kind = case['scenario']
            if kind not in {'mean', 'median', 'integer_root', 'hypotenuse'}:
                continue
            q = case['inputs']['question']
            numbers = list(map(int, re.findall(r'-?\d+', q)))
            expected = Fraction(case['inputs']['expected'])
            with self.subTest(id=case['id']):
                if kind == 'mean':
                    self.assertEqual(expected, statistics.mean(map(Fraction, numbers)))
                elif kind == 'median':
                    self.assertEqual(expected, statistics.median(list(map(Fraction, numbers))))
                elif kind == 'integer_root':
                    self.assertEqual(expected, math.isqrt(numbers[0]))
                else:
                    self.assertAlmostEqual(float(expected), math.hypot(*numbers), delta=0.00005)

    def test_range_expectations_cross_checked(self):
        for case in self.cases[:500]:
            args = list(map(int, re.findall(r'-?\d+', case['inputs']['question'])))
            oracle = case['oracle']
            with self.subTest(id=case['id']):
                if oracle == 'range_error':
                    with self.assertRaises(ValueError):
                        range(*args)
                else:
                    values = range(*args)
                    result = list(values) if oracle == 'range_list' else [len(values), values[0], values[-1], values.step]
                    self.assertEqual(result, case['inputs']['expected'])

    def sample(self, oracle):
        return next(c for c in self.cases if c['oracle'] == oracle)

    def answer(self, text):
        return text + '\n\nSINAPSE · Referências locais · [fonte](https://example.org)'

    def test_number_checks_primary_result_not_incidental_value(self):
        c = self.sample('number')
        n = c['inputs']['expected']
        self.assertTrue(check_answer(c, self.answer(f'Resultado **{n}**.')))
        self.assertFalse(check_answer(c, self.answer(f'Resultado **9999999**. O valor {n} foi citado.')))
        self.assertFalse(check_answer(c, f'Resultado **{n}**.'))

    def test_list_and_summary_oracles(self):
        c = next(c for c in self.cases if c['oracle'] == 'range_list' and c['inputs']['expected'] == [0, 1])
        self.assertTrue(check_answer(c, self.answer('Você vai obter `[0, 1]`.')))
        for value in ('[0, true]', '[1, 0]', '[0, 1, 2]', '[0, 1.0]'):
            self.assertFalse(check_answer(c, self.answer(f'Você vai obter `{value}`.')))
        c = self.sample('range_summary')
        n, first, last, step = c['inputs']['expected']
        self.assertTrue(check_answer(c, self.answer(f'A lista teria {n} valores. Começa em `{first}` e termina em `{last}`, com passo `{step}`.')))
        self.assertFalse(check_answer(c, self.answer(f'A lista teria {n} valores. Começa em `{first}` e termina em `{last+1}`, com passo `{step}`.')))

    def test_unit_oracle_preserves_case(self):
        c = self.sample('unit')
        n, unit = c['inputs']['expected']
        self.assertTrue(check_answer(c, self.answer(f'Equivale a **{n} {unit}**.')))
        self.assertFalse(check_answer(c, self.answer(f'Equivale a **{n} {unit.lower()}**.')))

    def test_abstention_is_not_a_conflict_or_error_message(self):
        c = self.sample('none')
        self.assertTrue(check_answer(c, None))
        self.assertFalse(check_answer(c, 'Não consegui confirmar.'))
        self.assertFalse(check_answer(c, ''))

    def test_error_and_count_oracles(self):
        c = self.sample('range_error')
        self.assertTrue(check_answer(c, self.answer('O Python lança um `ValueError` porque o passo é zero.')))
        self.assertFalse(check_answer(c, self.answer('`TypeError` porque o passo é zero.')))
        c = self.sample('count')
        self.assertTrue(check_answer(c, self.answer('**3 produtos**, **2** com preço.')))
        self.assertFalse(check_answer(c, self.answer('**2 produtos**, **3** com preço.')))


if __name__ == '__main__':
    unittest.main()
