"""Use a separately delivered client-key JSON. Never place credentials in source."""
import argparse
import json
import urllib.error
import urllib.request

parser = argparse.ArgumentParser(description='Call a model through GPU Harbor')
parser.add_argument('--credentials', required=True, help='Path to separately delivered gpu-harbor-comfyui-keys.json')
parser.add_argument('--client', default='ComfyUI-01')
parser.add_argument('--prompt', default='你好，请用一句话介绍自己。')
args = parser.parse_args()
with open(args.credentials, encoding='utf-8-sig') as handle:
    config = json.load(handle)
client = next(c for c in config['clients'] if c['client'] == args.client)
request = urllib.request.Request(client['base_url'] + '/chat/completions',
    data=json.dumps({'model': client['model_id'], 'messages': [{'role': 'user', 'content': args.prompt}], 'max_tokens': 128}).encode(),
    headers={'Authorization': 'Bearer ' + client['api_key'], 'Content-Type': 'application/json'})
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
try:
    with opener.open(request, timeout=180) as response:
        value = json.load(response)
    print(value['choices'][0]['message']['content'])
except urllib.error.HTTPError as error:
    print('HTTP', error.code, error.read().decode())
    raise SystemExit(1)
