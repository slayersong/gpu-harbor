"""Call either local NIM API through its SSH tunnel; keys stay in the JSON file."""
import argparse
import json
from pathlib import Path
import urllib.error
import urllib.request


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--credentials', type=Path, default=Path(__file__).with_name('nim-api-credentials.json'))
    parser.add_argument('--model', choices=['qwen', 'phi', 'both'], default='both')
    parser.add_argument('--prompt', default='Please briefly introduce yourself.')
    parser.add_argument('--max-tokens', type=int, default=128)
    args = parser.parse_args()
    if not 1 <= args.max_tokens <= 1024:
        parser.error('--max-tokens must be between 1 and 1024')
    config = json.loads(args.credentials.read_text(encoding='utf-8-sig'))
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for model in config['models']:
        if args.model == 'qwen' and 'Qwen' not in model['name']:
            continue
        if args.model == 'phi' and 'Phi' not in model['name']:
            continue
        base = model.get('base_url', f"http://127.0.0.1:{model['local_port']}/v1")
        body = json.dumps({
            'model': model['name'],
            'messages': [{'role': 'user', 'content': args.prompt}],
            'max_tokens': args.max_tokens,
            'temperature': 0,
        }).encode('utf-8')
        request = urllib.request.Request(base.rstrip('/') + '/chat/completions', data=body,
                                        headers={'Content-Type': 'application/json',
                                                 'Authorization': 'Bearer ' + model['api_key']})
        try:
            with opener.open(request, timeout=180) as response:
                answer = json.load(response)
        except urllib.error.HTTPError as error:
            raise SystemExit(f"{model['name']}: HTTP {error.code}; check endpoint and matching key.") from None
        except urllib.error.URLError:
            raise SystemExit(f"{model['name']}: connection failed; check SSH tunnel and model readiness.") from None
        print(model['name'])
        print(answer['choices'][0]['message']['content'])
        print()


if __name__ == '__main__':
    main()
