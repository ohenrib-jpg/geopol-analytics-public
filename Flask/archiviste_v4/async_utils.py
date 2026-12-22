# Flask/archiviste_v4/async_utils.py
"""
Utilitaires pour gérer l'asynchronisme dans Flask
"""

import asyncio
import functools
import logging

logger = logging.getLogger(__name__)


def run_async_in_thread(func):
    """
    Décorateur pour exécuter une fonction async dans un thread séparé
    Utile pour Flask qui ne supporte pas nativement async
    """
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            # Créer une nouvelle boucle d'événements
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            
            try:
                # Exécuter la coroutine
                result = loop.run_until_complete(func(*args, **kwargs))
                return result
            finally:
                loop.close()
        except RuntimeError as e:
            # Si déjà dans une boucle d'événements
            logger.warning(f"RuntimeError dans run_async_in_thread: {e}")
            try:
                # Essayer d'utiliser la boucle existante
                loop = asyncio.get_event_loop()
                if loop.is_running():
                    # Si la boucle est déjà en cours d'exécution, exécuter dans un thread
                    import concurrent.futures
                    with concurrent.futures.ThreadPoolExecutor() as executor:
                        future = executor.submit(
                            lambda: asyncio.run(func(*args, **kwargs))
                        )
                        return future.result()
                else:
                    return loop.run_until_complete(func(*args, **kwargs))
            except Exception as e2:
                logger.error(f"Erreur dans wrapper async: {e2}")
                raise
        except Exception as e:
            logger.error(f"Erreur dans run_async_in_thread: {e}")
            raise
    
    return wrapper


def sync_to_async(func):
    """
    Convertit une fonction synchrone en fonction asynchrone
    """
    @functools.wraps(func)
    async def wrapper(*args, **kwargs):
        try:
            # Exécuter dans un thread pour ne pas bloquer
            loop = asyncio.get_event_loop()
            return await loop.run_in_executor(
                None, 
                functools.partial(func, *args, **kwargs)
            )
        except Exception as e:
            logger.error(f"Erreur dans sync_to_async: {e}")
            raise
    
    return wrapper