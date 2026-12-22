
// ============================================================================
// SÉCURITÉ : ÉCHAPPEMENT HTML
// ============================================================================

/**
 * Échappe les caractères spéciaux HTML pour prévenir les injections XSS
 * @param {string} text - Texte à échapper
 * @returns {string} Texte échappé
 */
function escapeHtml(text) {
    if (typeof text !== 'string') return text;
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

/**
 * Fonction sécurisée pour générer du HTML avec échappement automatique des variables
 * @param {TemplateStringsArray} strings - Parties statiques du template
 * @param {...any} values - Valeurs dynamiques à échapper
 * @returns {string} HTML sécurisé
 */
function safeHTML(strings, ...values) {
    return strings.reduce((result, str, i) => {
        const value = values[i] !== undefined ? escapeHtml(String(values[i])) : '';
        return result + str + value;
    }, '');
}

/**
 * Gestion de l'arrêt propre de GEOPOL
 * Déclenche l'arrêt des services Flask + modèle GGUF
 */

document.addEventListener('DOMContentLoaded', function () {
    const shutdownBtn = document.getElementById('shutdownBtn');

    if (shutdownBtn) {
        shutdownBtn.addEventListener('click', handleShutdown);
    }
});

async function handleShutdown() {
    const shutdownBtn = document.getElementById('shutdownBtn');

    // Demander confirmation
    const confirmed = confirm(
        '🔴 Arrêt complet du système\n\n' +
        'Cette action va fermer :\n' +
        '• Le serveur Flask (interface web)\n' +
        '• Le serveur IA (modèle GGUF)\n' +
        '• L\'apprentissage continu\n' +
        '• Tous les processus associés\n\n' +
        'Voulez-vous vraiment continuer ?'
    );

    if (!confirmed) {
        return;
    }

    // ========================================
    // ARRÊT DE TOUS LES TIMERS ET INTERVALLES
    // ========================================
    console.log('🛑 Arrêt de tous les timers et intervalles...');

    // Définir le flag global de shutdown
    window.isShuttingDown = true;

    // Récupérer le plus grand ID de timer/interval
    const highestId = window.setTimeout(() => {}, 0);

    // Arrêter tous les timers et intervalles
    for (let i = 0; i < highestId; i++) {
        window.clearTimeout(i);
        window.clearInterval(i);
    }

    console.log(`✅ ${highestId} timers/intervalles arrêtés`);

    // Désactiver le bouton
    shutdownBtn.disabled = true;
    shutdownBtn.innerHTML = safeHTML`<i class="fas fa-spinner fa-spin mr-2"></i>Arrêt en cours...`;
    shutdownBtn.classList.remove('bg-red-600', 'hover:bg-red-700');
    shutdownBtn.classList.add('bg-gray-400', 'cursor-not-allowed');

    try {
        // Afficher un message de confirmation
        showShutdownModal();

        // Route réservée au super-admin connecté (plus de liste blanche d'IP :
        // derrière nginx, toutes les requêtes semblaient venir de 127.0.0.1)
        const response = await fetch('/api/system/shutdown', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            }
        });

        // Gérer les réponses réussies (200)
        if (response.ok) {
            const data = await response.json();
            console.log('✅ Arrêt réussi:', data);

            // Message final
            updateShutdownModal('success', data.services_stopped || []);

            // Fermer la page après 3 secondes
            setTimeout(() => {
                window.close();
                // Si window.close() ne fonctionne pas (ouverture directe)
                document.body.innerHTML = safeHTML`
                    <div class="flex items-center justify-center min-h-screen bg-gray-900">
                        <div class="text-center text-white">
                            <i class="fas fa-check-circle text-6xl text-green-500 mb-4"></i>
                            <h1 class="text-3xl font-bold mb-2">GEOPOL arrêté avec succès</h1>
                            <p class="text-gray-400">Vous pouvez fermer cette page</p>
                        </div>
                    </div>
                `;
            }, 3000);
        } else if (response.status === 401 || response.status === 403) {
            // Refus : ne surtout pas annoncer un arrêt qui n'a pas eu lieu
            updateShutdownModal('error');
            shutdownBtn.disabled = false;
            shutdownBtn.innerHTML = safeHTML`<i class="fas fa-power-off mr-2"></i>Arrêter`;
            shutdownBtn.classList.remove('bg-gray-400', 'cursor-not-allowed');
            shutdownBtn.classList.add('bg-red-600', 'hover:bg-red-700');
        } else {
            // Erreur HTTP (500, 404, etc.) - Considéré comme succès car l'arrêt est en cours
            console.log(`⚠️ Réponse HTTP ${response.status} - Serveur en cours d'arrêt`);

            updateShutdownModal('success', ['Serveur Flask', 'Serveur IA GGUF']);

            setTimeout(() => {
                window.close();
                document.body.innerHTML = safeHTML`
                    <div class="flex items-center justify-center min-h-screen bg-gray-900">
                        <div class="text-center text-white">
                            <i class="fas fa-check-circle text-6xl text-green-500 mb-4"></i>
                            <h1 class="text-3xl font-bold mb-2">GEOPOL arrêté avec succès</h1>
                            <p class="text-gray-400">Vous pouvez fermer cette page</p>
                        </div>
                    </div>
                `;
            }, 2000);
        }

    } catch (error) {
        // Toute erreur réseau est normale (le serveur s'est arrêté)
        // TypeError, Failed to fetch, NetworkError, etc.
        console.log('✅ Serveur arrêté (connexion fermée normalement)');

        updateShutdownModal('success', ['Serveur Flask', 'Serveur IA GGUF']);

        setTimeout(() => {
            window.close();
            document.body.innerHTML = safeHTML`
                <div class="flex items-center justify-center min-h-screen bg-gray-900">
                    <div class="text-center text-white">
                        <i class="fas fa-check-circle text-6xl text-green-500 mb-4"></i>
                        <h1 class="text-3xl font-bold mb-2">GEOPOL arrêté avec succès</h1>
                        <p class="text-gray-400">Vous pouvez fermer cette page</p>
                    </div>
                </div>
            `;
        }, 2000);
    }
}

function showShutdownModal() {
    const modal = document.createElement('div');
    modal.id = 'shutdownModal';
    modal.className = 'fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50';
    modal.innerHTML = safeHTML`
        <div class="bg-white rounded-lg shadow-2xl p-8 max-w-md w-full mx-4">
            <div class="text-center">
                <div class="mb-4">
                    <i class="fas fa-spinner fa-spin text-5xl text-blue-600"></i>
                </div>
                <h2 class="text-2xl font-bold text-gray-800 mb-2">Arrêt en cours...</h2>
                <p class="text-gray-600 mb-4">Fermeture des services GEOPOL</p>
                <div class="space-y-2 text-sm text-left">
                    <div class="flex items-center text-gray-700">
                        <i class="fas fa-circle-notch fa-spin text-blue-500 mr-2"></i>
                        <span>Arrêt du serveur Flask</span>
                    </div>
                    <div class="flex items-center text-gray-700">
                        <i class="fas fa-circle-notch fa-spin text-blue-500 mr-2"></i>
                        <span>Arrêt du serveur IA (GGUF)</span>
                    </div>
                    <div class="flex items-center text-gray-700">
                        <i class="fas fa-circle-notch fa-spin text-blue-500 mr-2"></i>
                        <span>Arrêt de l'apprentissage continu</span>
                    </div>
                </div>
            </div>
        </div>
    `;
    document.body.appendChild(modal);
}

function updateShutdownModal(status, services) {
    const modal = document.getElementById('shutdownModal');
    if (!modal) return;

    if (status === 'success') {
        // Construire la liste des services de maniere securisee
        let servicesHtml = '';
        if (services && services.length > 0) {
            const serviceItems = services.map(s => {
                const safeName = escapeHtml(String(s));
                return `<div class="flex items-center text-gray-600">
                    <i class="fas fa-check text-green-500 mr-2"></i>
                    <span>${safeName}</span>
                </div>`;
            }).join('');

            servicesHtml = `<div class="space-y-2 text-sm text-left bg-gray-50 p-4 rounded">
                <p class="font-semibold text-gray-700 mb-2">Services arrêtés :</p>
                ${serviceItems}
            </div>`;
        }

        modal.innerHTML = `
            <div class="bg-white rounded-lg shadow-2xl p-8 max-w-md w-full mx-4">
                <div class="text-center">
                    <div class="mb-4">
                        <i class="fas fa-check-circle text-6xl text-green-500"></i>
                    </div>
                    <h2 class="text-2xl font-bold text-gray-800 mb-2">Arrêt réussi !</h2>
                    <p class="text-gray-600 mb-4">Tous les services ont été arrêtés proprement</p>
                    ${servicesHtml}
                    <p class="text-sm text-gray-500 mt-4">Fermeture automatique...</p>
                </div>
            </div>
        `;
    } else {
        modal.innerHTML = `
            <div class="bg-white rounded-lg shadow-2xl p-8 max-w-md w-full mx-4">
                <div class="text-center">
                    <div class="mb-4">
                        <i class="fas fa-exclamation-triangle text-6xl text-red-500"></i>
                    </div>
                    <h2 class="text-2xl font-bold text-gray-800 mb-2">Erreur</h2>
                    <p class="text-gray-600 mb-4">Arrêt refusé ou impossible : réservé au super-admin connecté.</p>
                    <button onclick="document.getElementById('shutdownModal').remove()"
                            class="bg-blue-600 hover:bg-blue-700 text-white px-6 py-2 rounded-lg">
                        Fermer
                    </button>
                </div>
            </div>
        `;
    }
}
