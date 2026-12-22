"""
Client pour interagir avec les API de LLM distants (OpenAI, Anthropic, etc.)
"""
import os
import logging
import json
from openai import OpenAI

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class RemoteLLMClient:
    """
    Client pour la génération de texte via des API de LLM distants.
    """

    def __init__(self, api_keys_manager):
        """
        Initialise le client LLM distant.

        Args:
            api_keys_manager: Une instance de APIKeysManager pour récupérer les clés API.
        """
        self.api_keys_manager = api_keys_manager
        self.clients = self._initialize_clients()

    def _initialize_clients(self):
        """
        Initialise les clients API pour les services disponibles.
        """
        clients = {}
        
        # Initialiser le client OpenAI
        openai_creds = self.api_keys_manager.get_api_key('openai')
        if openai_creds and openai_creds.get('api_key'):
            try:
                clients['openai'] = OpenAI(api_key=openai_creds.get('api_key'))
                logger.info("Client OpenAI initialisé avec succès.")
            except Exception as e:
                logger.error(f"Erreur lors de l'initialisation du client OpenAI : {e}")
        else:
            logger.warning("Clé API OpenAI non trouvée. Le client OpenAI ne sera pas disponible.")

        # D'autres clients (Anthropic, Mistral, etc.) peuvent être initialisés ici de la même manière
        
        return clients

    def list_available_providers(self):
        """
        Liste les fournisseurs de services LLM distants qui sont configurés et prêts à être utilisés.
        """
        return list(self.clients.keys())

    def generate_analysis(self, prompt: str, context: str, provider: str = 'auto', stream: bool = False):
        """
        Génère une analyse en utilisant un LLM distant.

        Args:
            prompt (str): Le prompt principal pour la génération.
            context (str): Le contexte RAG à inclure.
            provider (str): Le fournisseur à utiliser ('openai', 'anthropic', etc.). 
                            Si 'auto', sélectionne le premier disponible.
            stream (bool): Si True, retourne un générateur pour le streaming.

        Returns:
            Le texte généré (str) ou un générateur si stream=True.
        """
        if provider == 'auto':
            available_providers = self.list_available_providers()
            if not available_providers:
                raise ValueError("Aucun fournisseur de LLM distant n'est configuré.")
            selected_provider = available_providers[0]
            logger.info(f"Fournisseur 'auto' sélectionné : {selected_provider}")
        else:
            selected_provider = provider

        if selected_provider not in self.clients:
            raise ValueError(f"Le fournisseur '{selected_provider}' n'est pas disponible ou configuré.")

        full_prompt = f"{context}\n\n{prompt}"

        if selected_provider == 'openai':
            return self._generate_with_openai(full_prompt, stream)
        # Les appels à d'autres fournisseurs iraient ici
        else:
            raise NotImplementedError(f"La génération avec le fournisseur '{selected_provider}' n'est pas encore implémentée.")

    def _generate_with_openai(self, prompt: str, stream: bool):
        """
        Génère du texte en utilisant l'API OpenAI.
        """
        client = self.clients.get('openai')
        if not client:
            raise ValueError("Le client OpenAI n'est pas initialisé.")

        try:
            response = client.chat.completions.create(
                model="gpt-4-turbo",  # ou un autre modèle approprié
                messages=[
                    {"role": "system", "content": "Vous êtes un assistant expert en analyse géopolitique et stratégique."},
                    {"role": "user", "content": prompt}
                ],
                stream=stream
            )

            if stream:
                def stream_generator():
                    for chunk in response:
                        content = chunk.choices[0].delta.content
                        if content:
                            yield content
                return stream_generator()
            else:
                return response.choices[0].message.content

        except Exception as e:
            logger.error(f"Erreur lors de l'appel à l'API OpenAI : {e}")
            if stream:
                def error_stream():
                    yield f"Erreur OpenAI : {e}"
                return error_stream()
            return f"Erreur OpenAI : {e}"
