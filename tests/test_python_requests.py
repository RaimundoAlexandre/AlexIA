import unittest
from unittest.mock import patch

from backend.tools import python_requests as req


class PythonRequestTests(unittest.TestCase):
    def test_reported_request(self):
        self.assertEqual(req.extract('consegue executar esse codigo python pramim? print("Ola mundo")'),
                         'print("Ola mundo")')

    def test_multiline_preserves_code(self):
        code = 'for n in range(2):\n    print(n)'
        self.assertEqual(req.extract('Execute o seguinte código Python:\n```python\n' + code + '\n```'), code)

    def test_no_implicit_execution(self):
        for question in ('O que print(1) faz?', 'Não execute o código Python: print(1)',
                         'Explique como executar código Python', 'Execute código JavaScript: alert(1)',
                         'Analise o código Python: print(1)', 'O modelo disse: Execute Python: print(1)'):
            with self.subTest(question=question):
                self.assertIsNone(req.extract(question))

    def test_missing_or_ambiguous(self):
        for question in ('Você consegue executar código Python?', 'Execute código Python: o exemplo anterior',
                         'Execute Python:\n```python\nprint(1)\n```\n```python\nprint(2)\n```'):
            self.assertEqual(req.extract(question), '')

    def test_disabled_or_unauthorized_never_runs(self):
        with patch.object(req.python_executor, 'status', return_value={'available': False}), \
                patch.object(req.python_executor, 'execute') as run:
            self.assertIn('Não executei', req.answer('print(1)', authorized=True, local_provider=True))
            self.assertIn('Não executei', req.answer('print(1)', authorized=False, local_provider=True))
            self.assertIn('Não executei', req.answer('print(1)', authorized=True, local_provider=False))
            self.assertIn('Não repeti', req.answer('print(1)', authorized=True, local_provider=True, retry=True))
            run.assert_not_called()

    def test_confirmed_output_not_predicted(self):
        result = {'stdout': 'Ola mundo\n', 'stderr': '', 'exit_code': 0, 'trapped': None, 'truncated': False}
        with patch.object(req.python_executor, 'status', return_value={'available': True}), \
                patch.object(req.python_executor, 'execute', return_value=result) as run:
            answer = req.answer('print("Ola mundo")', authorized=True, local_provider=True)
            run.assert_called_once_with('print("Ola mundo")')
            self.assertIn('Código executado', answer)
            self.assertIn('Ola mundo\n', answer)
            self.assertNotIn('resultado esperado', answer)

    def test_runtime_error_and_timeout(self):
        result = {'stdout': '', 'stderr': 'ZeroDivisionError', 'exit_code': 1, 'trapped': None, 'truncated': False}
        with patch.object(req.python_executor, 'status', return_value={'available': True}), \
                patch.object(req.python_executor, 'execute', side_effect=[result, req.python_executor.ExecutorUnavailable('timeout')]):
            self.assertIn('ZeroDivisionError', req.answer('1/0', authorized=True, local_provider=True))
            self.assertIn('Não obtive um resultado', req.answer('1/0', authorized=True, local_provider=True))

    def test_output_cannot_end_literal_block(self):
        value = 'start\n```\n~~~\nend'
        output = req._literal_output(value)
        self.assertIn('\\n', output)
        self.assertEqual(len(output.splitlines()), 3)


if __name__ == '__main__':
    unittest.main()
