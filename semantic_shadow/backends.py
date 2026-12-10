"""Explicit semantic mode selection; no implicit local/cloud fallback."""
from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field

from .core import Strict, lexical_config
from .onnx_backend import LocalOnnxNLI, ModelUnavailable


class BackendSelection(Strict):
    mode: Literal['lexical','local_onnx','remote_api','disabled']
    model_directory: str | None = Field(default=None,max_length=500)
    model_manifest: str | None = Field(default=None,max_length=500)
    remote_opt_in: bool = False


def resolve(selection: BackendSelection) -> dict:
    if selection.mode == 'disabled':
        return {'mode':'disabled','status':'disabled','backend':None}
    if selection.mode == 'lexical':
        return {'mode':'lexical','status':'available_for_relatedness_only',
                'backend':lexical_config()}
    if selection.mode == 'remote_api':
        return {'mode':'remote_api','status':'unavailable',
                'reason':'no_verified_provider_or_explicit_transaction_data_opt_in',
                'backend':None,'network_requests':0}
    if not selection.model_directory or not selection.model_manifest:
        return {'mode':'local_onnx','status':'unavailable',
                'reason':'model_path_or_manifest_missing','backend':None}
    try:
        model = LocalOnnxNLI(Path(selection.model_directory),Path(selection.model_manifest))
    except (ModelUnavailable, OSError, ValueError) as exc:
        return {'mode':'local_onnx','status':'unavailable','reason':type(exc).__name__,
                'backend':None}
    return {'mode':'local_onnx','status':'available','backend':model}
