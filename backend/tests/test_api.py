import io
import json
from PIL import Image
import pytest
import httpx
from fastapi.testclient import TestClient
from backend.main import app
from backend import services

client = TestClient(app)


def test_health_advertises_shared_schema_and_model_versions():
    from backend.version import CONTRACT
    response = client.get('/api/health')
    assert response.status_code == 200
    assert response.json()['status'] == 'ok'
    assert {key: response.json()[key] for key in CONTRACT} == CONTRACT


@pytest.mark.parametrize('id,parameters', [
    ('pendulum', {'initialVelocity': 0.75}),
    ('neuron', {'stimulusDuration': 3, 'stimulusPosition': 8}),
])
def test_upgraded_frontend_parameters_are_accepted_and_preserved(id, parameters):
    response = client.post(f'/api/simulations/{id}/run', json={'parameters': parameters})
    assert response.status_code == 200
    result = response.json()
    assert all(result['parameters'][key] == value for key, value in parameters.items())
    if id == 'pendulum':
        assert result['series'][0]['secondary'] == pytest.approx(0.75)
    else:
        assert len(result['series'][0]['state']) == 24

def image_bytes():
    stream = io.BytesIO()
    Image.new('RGB', (32, 32), 'white').save(stream, format='PNG')
    return stream.getvalue()

def test_registry_has_models_units_schema_limits_and_sources():
    response = client.get('/api/experiments')
    assert response.status_code == 200
    assert len(response.json()) == 3
    for entry in response.json():
        assert all(k in entry for k in ['model', 'units', 'parameters', 'initialConditions', 'equations', 'visualization', 'validation', 'limitations', 'source'])
        assert entry['parameters']['additionalProperties'] is False

def test_unknown_experiment():
    assert client.get('/api/experiments/fusion').status_code == 404
    assert client.post('/api/simulations/fusion/run', json={}).status_code == 404

@pytest.mark.parametrize('id', ['pendulum', 'indicator', 'neuron'])
def test_validation_endpoint_checks_numerical_invariants(id):
    body = client.post(f'/api/simulations/{id}/validate', json={'parameters':{}}).json()
    assert body['valid'] is True
    assert len(body['checks']) >= 2
    assert all(c['passed'] for c in body['checks'])

@pytest.mark.parametrize('id,parameters', [('pendulum', {'length': 0}), ('pendulum', {'mass': -1}), ('pendulum', {'angle': 90}), ('pendulum', {'code': 'anything'}), ('neuron', {'interval': 0}), ('indicator', {'initialConcentration': 1}), ('indicator', {'additions': [{'reagent':'base','volume':50,'concentration':.01}]*5})])
def test_parameter_ranges_and_allowlist(id, parameters):
    assert client.post(f'/api/simulations/{id}/run', json={'parameters': parameters}).status_code == 422

@pytest.mark.parametrize('id', ['pendulum', 'indicator', 'neuron'])
def test_run_schema_and_snapshots(id):
    response = client.post(f'/api/simulations/{id}/run', json={'parameters': {}})
    assert response.status_code == 200
    body = response.json()
    assert body['experiment'] == id
    assert len(body['series']) > 0
    assert body['series'][0]['t'] == 0
    assert body['engine']

def test_diagram_credentials_missing_is_explicit(monkeypatch):
    monkeypatch.delenv('BEDROCK_MODEL_ID', raising=False)
    response = client.post('/api/diagrams/analyze', files={'file': ('diagram.png', image_bytes(), 'image/png')})
    assert response.status_code == 503
    assert 'not configured' in response.json()['detail']

def test_upload_rejects_disguised_nonimage():
    response = client.post('/api/diagrams/analyze', files={'file': ('diagram.png', b'<script>not an image</script>', 'image/png')})
    assert response.status_code == 422

def test_upload_size_bound():
    response = client.post('/api/diagrams/analyze', files={'file': ('big.png', b'x' * (4*1024*1024+1), 'image/png')})
    assert response.status_code == 413

class BedrockStub:
    def __init__(self, mapping): self.mapping = mapping
    def converse(self, **kwargs):
        assert kwargs['inferenceConfig']['maxTokens'] == 1000
        assert isinstance(kwargs['messages'][0]['content'][0]['image']['source']['bytes'], bytes)
        return {'stopReason': 'end_turn', 'output': {'message': {'content': [{'text': json.dumps(self.mapping)}]}}}

@pytest.mark.parametrize('id,confidence,supported', [('pendulum', .94, True), ('neuron', .4, False), (None, .9, False)])
def test_diagram_mapping_confidence_and_registry(monkeypatch, id, confidence, supported):
    monkeypatch.setenv('BEDROCK_MODEL_ID', 'test-model')
    monkeypatch.delenv('S3_BUCKET', raising=False)
    mapping = dict(subject='Physics', components=['pivot','bob'], experimentId=id, confidence=confidence, uncertainty='Test fixture', parameters={})
    monkeypatch.setattr(services, 'aws_client', lambda _: BedrockStub(mapping))
    body = client.post('/api/diagrams/analyze', files={'file': ('diagram.png', image_bytes(), 'image/png')}).json()
    assert body['supported'] is supported
    assert body['storage'] == 'not-stored'
    assert (body['mapping']['experimentId'] is not None) == supported

def test_diagram_cannot_inject_invalid_parameters(monkeypatch):
    monkeypatch.setenv('BEDROCK_MODEL_ID', 'test-model')
    monkeypatch.setattr(services, 'aws_client', lambda _: BedrockStub(dict(subject='Physics', components=[], experimentId='pendulum', confidence=.99, uncertainty='', parameters={'length':-4})))
    response = client.post('/api/diagrams/analyze', files={'file': ('diagram.png', image_bytes(), 'image/png')})
    assert response.status_code == 422

def test_voice_fallback_recomputes_state(monkeypatch):
    monkeypatch.delenv('ELEVENLABS_API_KEY', raising=False)
    response = client.post('/api/voice/explain', json={'experiment':'indicator','parameters':{}, 'time':0})
    assert response.status_code == 200
    assert response.json()['provider'] == 'text-only'
    assert '2.00' in response.json()['text']
    assert response.json()['audio'] is None

def test_voice_does_not_trust_client_results():
    response = client.post('/api/voice/explain', json={'experiment':'indicator','parameters':{},'summary':{'ph':999}})
    assert response.status_code == 422

def test_grounded_bedrock_answer_and_real_speech_request_shape(monkeypatch):
    monkeypatch.setenv('BEDROCK_MODEL_ID', 'test-vision-and-text-model')
    monkeypatch.setenv('ELEVENLABS_API_KEY', 'test-key-not-a-real-secret')
    monkeypatch.setenv('ELEVENLABS_VOICE_ID', 'test-voice')
    class TutorStub:
        def converse(self, **kwargs):
            assert kwargs['inferenceConfig']['maxTokens'] == 400
            assert 'computedSnapshot' in kwargs['system'][0]['text']
            assert 'computedSummary' in kwargs['system'][0]['text']
            assert kwargs['messages'][0]['content'][0]['text'] == 'Why does mass cancel?'
            return {'stopReason':'end_turn','output':{'message':{'content':[{'text':'Mass cancels from the ideal equation; it changes the energy.'}]}}}
    monkeypatch.setattr(services, 'aws_client', lambda _: TutorStub())
    def speech_post(url, **kwargs):
        assert url == 'https://api.elevenlabs.io/v1/text-to-speech/test-voice'
        assert kwargs['json']['text'].startswith('Mass cancels')
        assert kwargs['headers']['xi-api-key'] == 'test-key-not-a-real-secret'
        return httpx.Response(200, content=b'test-audio', request=httpx.Request('POST',url))
    monkeypatch.setattr(services.httpx, 'post', speech_post)
    response = client.post('/api/voice/explain', json={'experiment':'pendulum','parameters':{},'question':'Why does mass cancel?'})
    assert response.status_code == 200
    assert response.json()['provider'] == 'elevenlabs'
    assert response.json()['guide'] == 'bedrock'
    assert response.json()['audio'] == 'dGVzdC1hdWRpbw=='

def test_failed_speech_keeps_written_observation(monkeypatch):
    monkeypatch.delenv('BEDROCK_MODEL_ID', raising=False)
    monkeypatch.setenv('ELEVENLABS_API_KEY', 'test-key')
    monkeypatch.setenv('ELEVENLABS_VOICE_ID', 'test-voice')
    def fail(*args, **kwargs):
        raise httpx.ConnectError('Test network failure')
    monkeypatch.setattr(services.httpx, 'post', fail)
    body = client.post('/api/voice/explain', json={'experiment':'indicator','parameters':{}}).json()
    assert body['provider'] == 'text-only'
    assert '2.00' in body['text']
    assert 'did not return audio' in body['note']
