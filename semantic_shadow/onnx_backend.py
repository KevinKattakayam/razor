"""Pinned local CPU NLI inference. No implicit network access or fallback."""
from __future__ import annotations

import hashlib
import json
import math
import os
import time
from functools import lru_cache
from pathlib import Path

import numpy as np

MODEL_ID = 'cross-encoder/nli-deberta-v3-xsmall'
MODEL_REVISION = 'a150876415327c80daeff35ca6f68f5ed8cf5c24'
LABELS = ('contradiction', 'entailment', 'neutral')
MAX_CHARS = 2000
MAX_TOKENS = 256


class ModelUnavailable(RuntimeError):
    pass


class LocalOnnxNLI:
    """Loads only the six explicitly provisioned, hash-checked files."""

    def __init__(self, model_dir: str | Path, manifest: str | Path):
        self.model_dir = Path(model_dir)
        spec = json.loads(Path(manifest).read_text())
        if spec.get('model_id') != MODEL_ID or spec.get('revision') != MODEL_REVISION:
            raise ModelUnavailable('model_identity_or_revision_mismatch')
        files = spec.get('files')
        if not isinstance(files, dict) or set(files) != {
            'onnx/model_quint8_avx2.onnx','tokenizer.json','tokenizer_config.json',
            'special_tokens_map.json','added_tokens.json','config.json'}:
            raise ModelUnavailable('artifact_manifest_incomplete')
        for name, expected in files.items():
            path = self.model_dir/name
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                raise ModelUnavailable('artifact_missing_or_hash_mismatch:' + name)
        config = json.loads((self.model_dir/'config.json').read_text())
        if config.get('id2label') != {str(i): name for i,name in enumerate(LABELS)}:
            raise ModelUnavailable('model_label_mapping_mismatch')
        tokenizer_config = json.loads((self.model_dir/'tokenizer_config.json').read_text())
        if not isinstance(tokenizer_config.get('model_max_length'), int) or tokenizer_config['model_max_length'] < MAX_TOKENS:
            raise ModelUnavailable('tokenizer_length_unsupported')
        os.environ['ORT_DISABLE_TELEMETRY'] = '1'
        try:
            import onnxruntime as ort
            from tokenizers import Tokenizer
        except ImportError as exc:
            raise ModelUnavailable('inference_dependency_unavailable') from exc
        self.tokenizer = Tokenizer.from_file(str(self.model_dir/'tokenizer.json'))
        if self.tokenizer.truncation is not None:
            raise ModelUnavailable('implicit_tokenizer_truncation_forbidden')
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        options.log_severity_level = 3
        started = time.perf_counter_ns()
        self.session = ort.InferenceSession(str(self.model_dir/'onnx/model_quint8_avx2.onnx'),
                                            sess_options=options, providers=['CPUExecutionProvider'])
        self.load_ms = (time.perf_counter_ns()-started)/1e6
        inputs = [(x.name,x.type) for x in self.session.get_inputs()]
        outputs = [(x.name,x.type,x.shape) for x in self.session.get_outputs()]
        if inputs != [('input_ids','tensor(int64)'),('attention_mask','tensor(int64)')]:
            raise ModelUnavailable('onnx_input_signature_mismatch')
        if len(outputs) != 1 or outputs[0][:2] != ('logits','tensor(float)') or outputs[0][2][-1] != 3:
            raise ModelUnavailable('onnx_output_signature_mismatch')
        self.model_sha256 = files['onnx/model_quint8_avx2.onnx']
        self.revision = spec['revision']
        self.request_count = 0

    @lru_cache(maxsize=256)
    def _score(self, premise: str, hypothesis: str) -> tuple[tuple[float,float,float], int, float]:
        if not all(isinstance(x,str) and x.strip() and len(x) <= MAX_CHARS for x in (premise,hypothesis)):
            raise ValueError('invalid_or_oversized_nli_text')
        encoding = self.tokenizer.encode(premise,hypothesis)
        if len(encoding.ids) > MAX_TOKENS:
            raise ValueError('nli_token_limit_exceeded_no_truncation')
        features = {'input_ids':np.asarray([encoding.ids],dtype=np.int64),
                    'attention_mask':np.asarray([encoding.attention_mask],dtype=np.int64)}
        started = time.perf_counter_ns()
        output = self.session.run(['logits'],features)[0]
        elapsed = (time.perf_counter_ns()-started)/1e6
        self.request_count += 1
        if output.shape != (1,3) or not np.isfinite(output).all():
            raise ValueError('invalid_nli_output')
        return tuple(float(v) for v in output[0]),len(encoding.ids),elapsed

    def infer(self, premise: str, hypothesis: str) -> dict:
        before = self._score.cache_info().hits
        raw,count,elapsed = self._score(premise,hypothesis)
        return {'backend':'local_onnx_avx2_quantized', 'model_id':MODEL_ID,
                'model_revision':self.revision,'artifact_sha256':self.model_sha256,
                'label_mapping':list(LABELS),
                'raw_logits':{name:raw[i] for i,name in enumerate(LABELS)},
                'relationship':LABELS[max(range(3),key=lambda i:raw[i])],
                'token_count':count,'input_truncated':False,
                'latency_ms':0.0 if self._score.cache_info().hits > before else elapsed,
                'cache_hit':self._score.cache_info().hits > before,
                'financial_risk_probability':None}

    def sanity_check(self) -> dict:
        cases = [('A person is eating rice.','A person is eating food.','entailment'),
                 ('The product contains sugar.','The product contains no sugar.','contradiction'),
                 ('A person is eating rice.','The sky is blue.','neutral')]
        results = []
        for premise,hypothesis,expected in cases:
            item = self.infer(premise,hypothesis)
            results.append({'expected':expected,'observed':item['relationship'],
                            'raw_logits':item['raw_logits'],'passed':item['relationship']==expected})
        return {'passed':all(x['passed'] for x in results),'cases':results}
