"""
Services Flask - Factory pour les services IA

Ce fichier fournit les fonctions factory pour les services IA
"""

def create_remote_llm_service(api_keys_manager=None):
    """Factory pour le service IA distant"""
    from .remote_llm_service import RemoteLLMService
    return RemoteLLMService(api_keys_manager)

def create_report_generator(local_llm_service=None, remote_llm_service=None, rag_pipeline=None, api_keys_manager=None, rag_indexer=None):
    """Factory pour le dispatcher de rapports"""
    from .report_generator import ReportGenerator
    return ReportGenerator(local_llm_service, remote_llm_service, rag_pipeline, api_keys_manager, rag_indexer=rag_indexer)