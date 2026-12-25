"""Run the model extraction over work/inputs/*.txt. The model call is one function so that it can be swapped.

To use a local model, pass another `ask(prompt, text) -> str` to `run`. Needs ANTHROPIC_API_KEY or an `ant` login.
"""
import json
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
MODEL = 'claude-haiku-5-5'

SCORES = {'type': 'array', 'items': {'type': 'array', 'items': {'type': ['string', 'integer', 'null']}}}
SIDE = {'type': 'object', 'additionalProperties': False,
        'required': ['tries', 'conversions', 'penalties', 'drop_goals', 'penalty_tries'],
        'properties': {'tries': SCORES, 'conversions': SCORES, 'penalties': SCORES, 'drop_goals': SCORES,
                       'penalty_tries': {'type': 'array', 'items': {'type': ['integer', 'null']}}}}
SCHEMA = {'type': 'object', 'additionalProperties': False, 'required': ['home', 'away'],
          'properties': {'home': SIDE, 'away': SIDE}}


def ask_claude(prompt, text):
    import anthropic
    reply = anthropic.Anthropic().messages.create(
        model=MODEL, max_tokens=8000, system=prompt,
        output_config={'format': {'type': 'json_schema', 'schema': SCHEMA}},
        messages=[{'role': 'user', 'content': text}])
    if reply.stop_reason != 'end_turn':
        raise RuntimeError(f'no usable reply: {reply.stop_reason}')
    print(reply.usage.input_tokens, 'in', reply.usage.output_tokens, 'out')
    return next(block.text for block in reply.content if block.type == 'text')


def run(ask=ask_claude):
    prompt = (HERE / 'PROMPT.md').read_text()
    for path in sorted((HERE / 'work' / 'inputs').glob('*.txt')):
        out = HERE / 'work' / 'outputs' / f'{path.stem}.json'
        if not out.exists():
            out.write_text(json.dumps(json.loads(ask(prompt, path.read_text()))))


if __name__ == '__main__':
    run()
