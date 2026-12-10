"""Offline semantic evidence only; never an execution decision."""
from .core import (BackendConfig, SemanticInput, SemanticProduct, SemanticQuestion,
                   analyze_lexical, analyze_nli, from_local_operation)

__all__ = ['BackendConfig', 'SemanticInput', 'SemanticProduct',
           'SemanticQuestion', 'analyze_lexical', 'analyze_nli', 'from_local_operation']
