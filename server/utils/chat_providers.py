"""Task-local adapters for the pdf2zh_next OpenAI translator."""
import math
import uuid

INDEX = 'index-translate'
GO = 'opencode-go'
BASE = {INDEX: 'https://index-translate.bilibili.com/v1',
        GO: 'https://opencode.ai/inference/go/openai/v1'}
INDEX_MODEL = 'Index-Translate-35B-A3B'
FLAG = '--zotero-chat-provider'


GO_CHOICES = {'provider', 'enabled', 'disabled', 'none', 'low', 'medium', 'high', 'xhigh', 'max'}


# Only translation generation controls may cross the job boundary.
GO_RANGES = {
    'temperature': (0, 2, float), 'top_p': (0, 1, float),
    'top_k': (1, 2147483647, int), 'max_tokens': (1, 2147483647, int),
    'frequency_penalty': (-2, 2, float), 'presence_penalty': (-2, 2, float),
    'seed': (-2147483648, 2147483647, int),
}


def generation_options(extra):
    if not isinstance(extra, dict):
        raise ValueError('Invalid OpenCode Go parameters')
    result = {}
    for key, value in extra.items():
        if key in ('go_reasoning', 'openai_timeout', 'openai_enable_json_mode') or value is None or value == '':
            continue
        if key == 'stop':
            stops = value if isinstance(value, list) else [value]
            if not 1 <= len(stops) <= 4 or not all(isinstance(v, str) and v for v in stops):
                raise ValueError('OpenCode Go: invalid stop sequences')
            result[key] = value
            continue
        if key not in GO_RANGES:
            raise ValueError('Unsupported OpenCode Go parameter: ' + key)
        lower, upper, convert = GO_RANGES[key]
        try:
            number = convert(str(value))
        except (ValueError, TypeError, OverflowError):
            raise ValueError(f'OpenCode Go: invalid {key}') from None
        if not math.isfinite(number) or not lower <= number <= upper:
            raise ValueError(f'OpenCode Go: {key} outside {lower}..{upper}')
        result[key] = number
    return result


def provider_argument(service, api):
    if service != GO:
        return service
    choice = (api.get('extraData') or {}).get('go_reasoning')
    if not choice:
        return GO
    if not isinstance(choice, str) or choice not in GO_CHOICES:
        raise ValueError("Invalid OpenCode Go reasoning setting")
    return f'{GO}:{choice}'


def parse_provider(argument):
    service, sep, choice = argument.partition(':')
    if service not in BASE or (sep and (service != GO or choice not in GO_CHOICES)):
        raise ValueError("Invalid chat provider")
    return service, choice


def go_options(model, choice):
    deepseek = model.lower().startswith('deepseek-v4')
    choice = choice or ('disabled' if deepseek else 'provider')
    if choice == 'provider':
        return {}
    if choice in ('disabled', 'enabled'):
        return {'thinking': {'type': choice}}
    if choice not in GO_CHOICES:
        raise ValueError("Invalid OpenCode Go reasoning setting")
    body = {'reasoning_effort': choice}
    if deepseek and choice != 'none':
        body['thinking'] = {'type': 'enabled'}
    return body


def provider_config(service, api):
    if service == INDEX:
        return dict(model=INDEX_MODEL, apiKey='index', apiUrl=BASE[INDEX], configMode='replace')
    key, model = api['apiKey'].strip(), api['model'].strip()
    if api.get('service', GO) != GO or api['apiUrl'].strip().rstrip('/') not in ('', BASE[GO]):
        raise ValueError('OpenCode Go requires ' + BASE[GO])
    if not key or not model:
        raise ValueError('OpenCode Go: API key is required. Select a Chat Completions model.')
    settings = {}
    extra = api.get("extraData") or {}
    if "openai_timeout" in extra:
        timeout = float(extra["openai_timeout"])
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("OpenCode Go: invalid timeout")
        settings["openai_timeout"] = str(timeout)
    if "openai_enable_json_mode" in extra:
        value = str(extra["openai_enable_json_mode"]).lower()
        if value not in ("true", "false"):
            raise ValueError("OpenCode Go: invalid JSON mode")
        settings["openai_enable_json_mode"] = value == "true"
    return dict(model=model, apiKey=key, apiUrl=BASE[GO], configMode='replace', extraData=settings)


def install_provider(argument):
    options = {}
    if isinstance(argument, tuple):
        argument, extra = argument
        options = generation_options(extra)
    service, choice = parse_provider(argument)
    from pdf2zh_next.translator.translator_impl.openai import OpenAITranslator
    original = OpenAITranslator.__init__
    session = str(uuid.uuid4())

    def init(self, *args, **kwargs):
        original(self, *args, **kwargs)
        if str(self.client.base_url).rstrip('/') != BASE[service]:
            raise ValueError('Unexpected translation endpoint for ' + service)
        headers = {'User-Agent': 'Zotero-PDF2zh/4.3.2', 'x-opencode-session': session}
        if service == INDEX:
            # Same translation options and client header as the public Index client.
            headers = {'User-Agent': 'Index-Translate-Client/1.0'}
            self.options.update(temperature=0.0, max_tokens=4096, stream=False, extra_body={
                'chat_template_kwargs': {'enable_thinking': False}})
        else:
            for key in (*GO_RANGES, 'reasoning_effort', 'extra_body', 'stop'):
                self.options.pop(key, None)
            body = go_options(self.model, choice)
            body.update(options)
            if body:
                self.add_cache_impact_parameters('go_generation', body)
                self.options['extra_body'] = body
            self.add_cache_impact_parameters('go_reasoning', choice or 'auto')
        if service == INDEX:
            from utils.free_routes import limit_index_client
            self.client = self.client.with_options(default_headers=headers, timeout=45, max_retries=0)
            limit_index_client(self.client)
        else:
            self.client = self.client.with_options(default_headers=headers)
        self.add_cache_impact_parameters('pdf2zh_provider', service)

    OpenAITranslator.__init__ = init
    def restore():
        OpenAITranslator.__init__ = original
    return restore
