// Error Capture System - Capture automatique des erreurs JavaScript pour le Dev Assistant
// Ce script intercepte les erreurs JS et les envoie au Dev Assistant pour analyse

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

class ErrorCaptureSystem {
    constructor() {
        this.errors = [];
        this.maxErrors = 50;
        this.enabled = true;
        this.autoAnalyzeThreshold = 3; // Nombre d'erreurs avant analyse automatique
        this.lastErrorTime = 0;
        this.debounceTime = 5000; // 5 secondes entre les envois
        this.errorQueue = [];
        this.sending = false;

        this.init();
        console.log('[ErrorCapture] Système initialisé');
    }

    init() {
        // Intercepter window.onerror
        const originalOnerror = window.onerror;
        window.onerror = (message, source, lineno, colno, error) => {
            this.captureError({
                type: 'window.onerror',
                message: String(message),
                source: source,
                lineno: lineno,
                colno: colno,
                stack: error ? error.stack : null,
                timestamp: new Date().toISOString(),
                userAgent: navigator.userAgent,
                url: window.location.href
            });

            // Appeler l'original si existant
            if (originalOnerror) {
                return originalOnerror(message, source, lineno, colno, error);
            }

            return false; // Ne pas empêcher la propagation par défaut
        };

        // Intercepter console.error
        const originalConsoleError = console.error;
        console.error = (...args) => {
            this.captureError({
                type: 'console.error',
                messages: args.map(arg => {
                    if (arg instanceof Error) return `${arg.name}: ${arg.message}`;
                    if (typeof arg === 'object') try { return JSON.stringify(arg, null, 2); } catch { return String(arg); }
                    return String(arg);
                }).join(' '),
                timestamp: new Date().toISOString(),
                stack: new Error().stack
            });

            // Appeler l'original
            originalConsoleError.apply(console, args);
        };

        // Intercepter les promesses non catchées
        window.addEventListener('unhandledrejection', (event) => {
            this.captureError({
                type: 'unhandledrejection',
                reason: event.reason ? String(event.reason) : 'Unknown',
                timestamp: new Date().toISOString(),
                stack: event.reason && event.reason.stack ? event.reason.stack : null
            });
        });

        // Intercepter les erreurs de chargement de ressources
        window.addEventListener('error', (event) => {
            if (event.target && (event.target.tagName === 'IMG' ||
                                 event.target.tagName === 'SCRIPT' ||
                                 event.target.tagName === 'LINK')) {
                this.captureError({
                    type: 'resource.error',
                    tag: event.target.tagName,
                    src: event.target.src || event.target.href,
                    timestamp: new Date().toISOString()
                });
            }
        }, true);

        // Démarrer le traitement par lots
        this.startBatchProcessing();
    }

    captureError(errorData) {
        if (!this.enabled) return;

        // Formater l'erreur
        const formattedError = {
            ...errorData,
            id: Date.now() + Math.random().toString(36).substr(2, 9),
            capturedAt: new Date().toISOString(),
            pageTitle: document.title,
            pageUrl: window.location.href
        };

        // Ajouter à la liste
        this.errors.push(formattedError);
        if (this.errors.length > this.maxErrors) {
            this.errors.shift();
        }

        // Ajouter à la file d'attente pour envoi
        this.errorQueue.push(formattedError);

        // Afficher l'erreur dans la console (pour débogage)
        console.log(`[ErrorCapture] Erreur détectée: ${formattedError.type} - ${formattedError.message || formattedError.messages}`);

        // Vérifier si on doit afficher le bouton d'assistance
        if (this.errors.length >= this.autoAnalyzeThreshold) {
            this.showAssistantButton();
        }
    }

    startBatchProcessing() {
        // Traiter la file d'attente toutes les 10 secondes
        this.batchTimer = setInterval(() => {
            if (this.remoteDisabled) return;
            if (this.errorQueue.length > 0 && !this.sending) {
                this.sendBatch();
            }
        }, 10000);
    }

    disableRemote(reason) {
        // L'agent n'accepte que la session super-admin (401/403/404 sinon) :
        // on arrete definitivement les envois au lieu de reessayer toutes les 10 s
        this.remoteDisabled = true;
        this.errorQueue = [];
        if (this.batchTimer) clearInterval(this.batchTimer);
        console.warn(`[ErrorCapture] Envoi au CLI Agent désactivé (${reason})`);
    }

    async sendBatch() {
        if (this.errorQueue.length === 0 || this.sending) return;

        this.sending = true;
        const batch = [...this.errorQueue];
        this.errorQueue = [];

        try {
            // Envoyer au Dev CLI Agent (process séparé)
            const response = await fetch('/dev-cli/task', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                },
                body: JSON.stringify({
                    type: 'error_analysis',
                    errors: batch,
                    page_info: {
                        title: document.title,
                        url: window.location.href,
                        timestamp: new Date().toISOString(),
                        userAgent: navigator.userAgent
                    }
                })
            });

            if ([401, 403, 404].includes(response.status)) {
                this.disableRemote('HTTP ' + response.status);
                return;
            }
            const data = await response.json();

            if (data.success) {
                console.log(`[ErrorCapture] ${batch.length} erreur(s) envoyées au CLI Agent (task: ${data.task_id})`);
                // Afficher le bouton pour voir les résultats
                this.showAssistantButton(data.task_id);
            } else {
                console.warn('[ErrorCapture] Erreur envoi:', data.error);
            }

        } catch (error) {
            // console.warn et non console.error : console.error est intercepte par ce
            // meme module, l'echec serait capture comme une nouvelle erreur (boucle)
            console.warn('[ErrorCapture] Erreur lors de l\'envoi des erreurs:', error);
            // Remettre les erreurs dans la file d'attente, sans depasser maxErrors
            this.errorQueue = [...batch, ...this.errorQueue].slice(-this.maxErrors);
        } finally {
            this.sending = false;
        }
    }

    showAssistantButton(taskId) {
        // Créer ou afficher le bouton d'assistance flottant
        let button = document.getElementById('error-assistant-button');

        if (!button) {
            button = document.createElement('button');
            button.id = 'error-assistant-button';
            button.innerHTML = safeHTML`<i class="fas fa-bug mr-2"></i>Erreurs détectées`;
            button.className = 'fixed bottom-20 right-6 z-50 bg-red-600 hover:bg-red-700 text-white font-semibold py-2 px-4 rounded-full shadow-lg transition-all hover:scale-105 flex items-center';
            button.onclick = () => this.openErrorAnalysis(taskId);

            // Ajouter après le bouton Dev CLI existant
            const devCliFab = document.getElementById('dev-cli-fab');
            if (devCliFab && devCliFab.parentNode) {
                devCliFab.parentNode.appendChild(button);
            } else {
                document.body.appendChild(button);
            }
        }

        // Stocker le taskId pour utilisation ultérieure
        if (taskId) {
            button.dataset.taskId = taskId;
            button.onclick = () => this.openErrorAnalysis(taskId);
        }

        button.classList.remove('hidden');

        // Masquer automatiquement après 60 secondes
        setTimeout(() => {
            button.classList.add('hidden');
        }, 60000);
    }

    openErrorAnalysis(taskId) {
        // Rediriger vers la page Dev CLI Agent
        if (taskId) {
            // Si on a un taskId, passer en paramètre pour afficher le résultat
            window.location.href = '/dev-cli/?task=' + taskId;
        } else {
            window.location.href = '/dev-cli/';
        }
    }

    generateErrorContext() {
        let context = `# ERREURS JAVASCRIPT DÉTECTÉES\n\n`;
        context += `Page: ${document.title}\n`;
        context += `URL: ${window.location.href}\n`;
        context += `Date: ${new Date().toLocaleString()}\n`;
        context += `Nombre d'erreurs: ${this.errors.length}\n\n`;

        context += `## Dernières erreurs:\n`;
        this.errors.slice(-10).forEach((error, i) => {
            context += `\n### Erreur ${i + 1} (${error.type}):\n`;
            if (error.message) context += `Message: ${error.message}\n`;
            if (error.messages) context += `Messages: ${error.messages}\n`;
            if (error.source) context += `Source: ${error.source}:${error.lineno}:${error.colno}\n`;
            if (error.stack) context += `Stack trace:\n${error.stack}\n`;
            context += `---\n`;
        });

        context += `\n## Contexte de la page:\n`;
        context += `User Agent: ${navigator.userAgent}\n`;
        context += `Cookies activés: ${navigator.cookieEnabled ? 'oui' : 'non'}\n`;
        context += `Langue: ${navigator.language}\n`;

        // Ajouter des informations sur les scripts chargés
        context += `\n## Scripts chargés:\n`;
        const scripts = document.querySelectorAll('script[src]');
        scripts.forEach((script, i) => {
            context += `${i + 1}. ${script.src}\n`;
        });

        return context;
    }

    triggerAutoAnalysis(errorBatch, taskId) {
        // Afficher le bouton d'erreurs avec le taskId
        console.log('[ErrorCapture] Tâche soumise au CLI Agent pour', errorBatch.length, 'erreur(s)');
        this.showAssistantButton(taskId);
    }

    getErrorCount() {
        return this.errors.length;
    }

    clearErrors() {
        this.errors = [];
        this.errorQueue = [];
    }

    enable() {
        this.enabled = true;
    }

    disable() {
        this.enabled = false;
    }
}

// Initialisation automatique
document.addEventListener('DOMContentLoaded', () => {
    window.ErrorCapture = new ErrorCaptureSystem();

    // Exposer des méthodes globales pour débogage
    window.debugErrors = () => {
        console.log('[ErrorCapture] Erreurs capturées:', window.ErrorCapture.errors);
        return window.ErrorCapture.errors;
    };

    console.log('[ErrorCapture] Système activé pour cette page');
});