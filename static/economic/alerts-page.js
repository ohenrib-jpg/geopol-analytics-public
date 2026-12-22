// Configuration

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

const API_BASE = '/economic/api/alerts';
let currentAlertId = null;
let indicatorsData = {};
// Catalogue des indicateurs surveillables, servi par l'API : exactement ce que la tâche de vérification sait lire
// (avant : liste codée ici, dont 10 indicateurs sur 18 n'étaient lus nulle part — ces alertes ne se déclenchaient jamais)
let catalogue = { data: [], types: {}, conditions: [], max: 10 };
// Alertes de compte : un visiteur lit les alertes partagées, créer / modifier est une fonction de compte
// (lu à l'usage : window.GEOPOL_USER est défini par base_emma.html APRÈS ce script — le lire au chargement donnait
// « visiteur » à tout le monde, formulaire masqué compris)
function isAuth() { return !!(window.GEOPOL_USER && window.GEOPOL_USER.authenticated); }

function askLogin(message) {
    if (typeof window.openAuthModal === 'function') {
        window.openAuthModal('login', message || 'Créer ou modifier une alerte est réservé aux comptes : connectez-vous, ou créez un compte gratuit.');
    }
}

function openAccountAlerts(ev) {
    if (ev) ev.preventDefault();
    if (typeof window.openAlertsModal === 'function') window.openAlertsModal();
}

async function loadCatalogue() {
    try {
        const res = await fetch(`${API_BASE}/indicators`);
        const body = await res.json();
        if (body.success) {
            catalogue = { data: body.data, types: body.types, conditions: body.conditions, max: body.max_per_user || 10 };
        }
    } catch (error) {
        console.error('[ALERTS] Erreur chargement du catalogue:', error);
    }
    const typeSelect = document.getElementById('indicator-type');
    if (typeSelect) {
        typeSelect.innerHTML = '';
        typeSelect.appendChild(new Option('Sélectionner…', ''));
        Object.keys(catalogue.types).forEach(t => {
            if (catalogue.data.some(i => i.type === t)) typeSelect.appendChild(new Option(catalogue.types[t], t));
        });
    }
    const limit = document.getElementById('limit-per-user');
    if (limit) limit.textContent = `${catalogue.max} alertes par compte`;
    // Seules les conditions que la tâche sait évaluer sont proposées
    document.querySelectorAll('.condition-btn').forEach(btn => {
        if (catalogue.conditions.length && !catalogue.conditions.includes(btn.dataset.condition)) btn.style.display = 'none';
    });
}

// Initialisation
document.addEventListener('DOMContentLoaded', function() {
    console.log('[ALERTS] Initialisation de la page des alertes');

    // Charger les données initiales
    loadCatalogue();
    loadAlertStats();
    loadAlertsList();
    loadTriggeredAlerts();

    // Gestion des onglets
    initTabs();

    // Gestion du formulaire
    initForm();

    // Gestion des filtres
    initFilters();
});

// Fonctions principales
async function loadAlertStats() {
    const container = document.getElementById('alert-stats');
    try {
        const response = await fetch(`${API_BASE}/stats`);
        const result = await response.json();

        if (result.success) {
            const stats = result.stats;
            container.innerHTML = safeHTML`
                <div class="stat-card">
                    <div class="stat-value">${stats.total_alerts}</div>
                    <div class="stat-label">Alertes totales</div>
                </div>
                <div class="stat-card">
                    <div class="stat-value">${stats.active_alerts}</div>
                    <div class="stat-label">Alertes actives</div>
                </div>
                <div class="stat-card">
                    <div class="stat-value">${stats.triggered_last_24h}</div>
                    <div class="stat-label">Déclenchées (24h)</div>
                </div>
            `;
        }
    } catch (error) {
        console.error('[ALERTS] Erreur chargement stats:', error);
        container.innerHTML = safeHTML`<div class="text-red-500">Erreur de chargement</div>`;
    }
}

async function loadAlertsList(filter = 'all') {
    const container = document.getElementById('alerts-list');
    try {
        const url = filter === 'all' ? API_BASE : `${API_BASE}?active_only=${filter === 'active'}`;
        const response = await fetch(url);
        const result = await response.json();

        if (result.success && result.data.length > 0) {
            container.innerHTML = result.data.map(alert => renderAlertCard(alert)).join('');
            attachAlertActions();
            populateChartIndicatorSelect(result.data);
        } else {
            container.innerHTML = safeHTML`
                <div class="empty-state">
                    <div class="empty-state-icon">
                        <i class="fas fa-bell-slash"></i>
                    </div>
                    <h3 class="text-lg font-semibold text-gray-700 mb-2">Aucune alerte configurée</h3>
                    <p class="text-gray-500">Créez votre première alerte pour surveiller les indicateurs économiques.</p>
                    <button onclick="switchTab('create')" class="btn btn-primary mt-4">
                        <i class="fas fa-plus mr-2"></i>Créer une alerte
                    </button>
                </div>
            `;
        }
    } catch (error) {
        console.error('[ALERTS] Erreur chargement alertes:', error);
        container.innerHTML = safeHTML`<div class="text-red-500">Erreur de chargement des alertes</div>`;
    }
}

async function loadTriggeredAlerts(hours = 24) {
    const container = document.getElementById('triggered-alerts-list');
    try {
        const response = await fetch(`${API_BASE}/triggered?hours=${hours}`);
        const result = await response.json();

        if (result.success && result.data.length > 0) {
            container.innerHTML = result.data.map(alert => renderTriggeredAlert(alert)).join('');
        } else {
            container.innerHTML = safeHTML`
                <div class="empty-state">
                    <div class="empty-state-icon">
                        <i class="fas fa-check-circle"></i>
                    </div>
                    <h3 class="text-lg font-semibold text-gray-700 mb-2">Aucune alerte déclenchée</h3>
                    <p class="text-gray-500">Aucune alerte n'a été déclenchée pendant cette période.</p>
                </div>
            `;
        }
    } catch (error) {
        console.error('[ALERTS] Erreur chargement alertes déclenchées:', error);
        container.innerHTML = safeHTML`<div class="text-red-500">Erreur de chargement</div>`;
    }
}

// Dernière vérification de l'alerte par la tâche (30 min) : toujours dire pourquoi elle s'est ou non déclenchée
const CHECK_WARN = {
    no_value: "⚠ Indicateur illisible à la dernière vérification : cette alerte ne peut pas se déclencher.",
    no_reference: "⚠ Cours précédent indisponible : la variation ne peut pas être calculée.",
    invalid: "⚠ Condition invalide : modifiez l'alerte pour choisir une condition."
};

function describeCheck(alert) {
    if (!alert.last_status) return { text: 'Pas encore vérifiée (vérification toutes les 30 minutes).', warn: false };
    const when = formatDateTime(alert.last_checked_at);
    const value = (typeof alert.last_value === 'number') ? alert.last_value.toLocaleString('fr-FR', { maximumFractionDigits: 2 }) : null;
    if (CHECK_WARN[alert.last_status]) return { text: `${CHECK_WARN[alert.last_status]} (${when})`, warn: true };
    const base = value !== null ? `Vérifiée ${when} — valeur ${value}` : `Vérifiée ${when}`;
    const verdict = {
        not_met: ' : condition non remplie.',
        triggered: ' : condition remplie, alerte déclenchée.',
        cooldown: ' : condition remplie, déjà signalée il y a moins de 4 h.'
    }[alert.last_status] || '.';
    return { text: base + verdict, warn: false };
}

// « hausse de plus de 2 % », « supérieur à 4000 » : une phrase, pas un symbole collé au seuil (« ↑ %2 % »)
const CONDITION_TEXT = {
    '>': 'supérieur à', '<': 'inférieur à', increase_pct: 'hausse de plus de', decrease_pct: 'baisse de plus de',
    change_abs: 'variation de plus de', change_pct: 'variation de plus de', increase_abs: 'hausse de plus de', decrease_abs: 'baisse de plus de'
};
function describeCondition(alert) {
    const unit = alert.threshold_type === 'percentage' ? ' %' : '';
    return `${CONDITION_TEXT[alert.condition] || '⚠ condition manquante :'} ${alert.threshold}${unit}`;
}

// Fonctions de rendu
function renderAlertCard(alert) {
    const statusClass = alert.active ? 'status-active' : 'status-inactive';
    const statusText = alert.active ? 'Active' : 'Inactive';
    const cardClass = alert.active ? 'active' : 'inactive';

    // Pré-construire les fragments HTML conditionnels (évite double-échappement safeHTML)
    const descPara = alert.description
        ? `<p class="text-gray-600 text-sm mt-1">${escapeHtml(String(alert.description))}</p>`
        : '';
    const sharedBadge = alert.owner === 'shared'
        ? '<span class="status-badge status-inactive" title="Alerte héritée d\'avant les comptes : visible de tous, modifiable par le super-admin seul">Partagée</span> '
        : '';
    const dashIcon = alert.dashboard_notification
        ? '<i class="fas fa-chart-line text-green-500" title="Affichée dans les alertes déclenchées"></i> Tableau de bord'
        : '';
    const toggleLabel = alert.active
        ? '<i class="fas fa-pause mr-1"></i> Désactiver'
        : '<i class="fas fa-play mr-1"></i> Activer';
    const check = describeCheck(alert);
    const checkColor = check.warn ? '#f87171' : 'var(--dim)';
    const actions = alert.can_edit ? `
            <div class="flex justify-end space-x-2 pt-4 border-t border-gray-100">
                <button class="btn btn-secondary btn-sm toggle-alert" data-alert-id="${escapeHtml(String(alert.id))}" data-active="${alert.active ? 'true' : 'false'}">
                    ${toggleLabel}
                </button>
                <button class="btn btn-secondary btn-sm edit-alert" data-alert-id="${escapeHtml(String(alert.id))}">
                    <i class="fas fa-edit mr-1"></i> Modifier
                </button>
                <button class="btn btn-danger btn-sm delete-alert" data-alert-id="${escapeHtml(String(alert.id))}">
                    <i class="fas fa-trash mr-1"></i> Supprimer
                </button>
            </div>` : '';

    return `
        <div class="alert-card ${escapeHtml(cardClass)}" data-alert-id="${escapeHtml(String(alert.id))}">
            <div class="flex justify-between items-start mb-4">
                <div>
                    <h3 class="font-bold text-lg text-gray-800">${escapeHtml(String(alert.name))}</h3>
                    ${descPara}
                </div>
                <span>${sharedBadge}<span class="status-badge ${escapeHtml(statusClass)}">${escapeHtml(statusText)}</span></span>
            </div>

            <div class="grid grid-cols-1 md:grid-cols-3 gap-4 mb-4">
                <div>
                    <div class="text-sm text-gray-500 mb-1">Indicateur</div>
                    <div class="alert-indicator">${escapeHtml(String(alert.indicator_id))} (${escapeHtml(String(alert.indicator_type))})</div>
                </div>
                <div>
                    <div class="text-sm text-gray-500 mb-1">Condition</div>
                    <div class="alert-condition">${escapeHtml(describeCondition(alert))}</div>
                </div>
                <div>
                    <div class="text-sm text-gray-500 mb-1">Affichage</div>
                    <div class="flex items-center space-x-2">${dashIcon}</div>
                </div>
            </div>

            <div class="alert-check" style="font-size:9px;font-family:var(--mono);color:${checkColor};margin-bottom:8px">${escapeHtml(check.text)}</div>
            ${actions}
        </div>
    `;
}

function renderTriggeredAlert(alert) {
    const conditionSymbol = getConditionSymbol(alert.condition);
    const actual = Number(alert.actual_value);
    const threshold = Number(alert.threshold);
    const gap = Math.abs(actual - threshold);

    return `
        <div class="alert-card triggered">
            <div class="flex justify-between items-start mb-3">
                <div>
                    <h3 class="font-bold text-lg text-gray-800">${escapeHtml(String(alert.alert_name || 'Alerte déclenchée'))}</h3>
                    <p class="text-gray-600 text-sm mt-1">
                        Déclenchée le ${escapeHtml(formatDateTime(alert.triggered_at))}
                    </p>
                </div>
                <span class="status-badge status-triggered">Déclenchée</span>
            </div>

            <div class="grid grid-cols-1 md:grid-cols-3 gap-4">
                <div>
                    <div class="text-sm text-gray-500 mb-1">Indicateur</div>
                    <div class="alert-indicator">${escapeHtml(String(alert.indicator_id))} (${escapeHtml(String(alert.indicator_type))})</div>
                </div>
                <div>
                    <div class="text-sm text-gray-500 mb-1">Valeur / Seuil</div>
                    <div class="flex items-center space-x-2">
                        <span class="font-bold ${actual > threshold ? 'text-green-600' : 'text-red-600'}">
                            ${escapeHtml(actual.toFixed(2))}
                        </span>
                        <span class="text-gray-400">${escapeHtml(conditionSymbol)}</span>
                        <span class="font-bold">${escapeHtml(threshold.toFixed(2))}</span>
                    </div>
                </div>
                <div>
                    <div class="text-sm text-gray-500 mb-1">Écart</div>
                    <div class="font-bold ${gap > 0 ? 'text-red-600' : 'text-green-600'}">
                        ${escapeHtml(gap.toFixed(2))}
                    </div>
                </div>
            </div>
        </div>
    `;
}

// Fonctions utilitaires
function getConditionSymbol(condition) {
    const symbols = {
        '>': '>',
        '<': '<',
        'increase_pct': '↑ %',
        'decrease_pct': '↓ %',
        'change_abs': 'Δ',
        'increase_abs': '↑',
        'decrease_abs': '↓'
    };
    return symbols[condition] || condition;
}

function formatDateTime(dateTime) {
    const date = new Date(dateTime);
    return date.toLocaleString('fr-FR', {
        day: '2-digit',
        month: '2-digit',
        year: 'numeric',
        hour: '2-digit',
        minute: '2-digit'
    });
}

// Gestion des onglets
function initTabs() {
    const tabs = document.querySelectorAll('#alert-tabs .tab');
    const panes = document.querySelectorAll('.tab-pane');

    tabs.forEach(tab => {
        tab.addEventListener('click', function() {
            const tabId = this.dataset.tab;

            // Mettre à jour les onglets actifs
            tabs.forEach(t => t.classList.remove('active'));
            this.classList.add('active');

            // Afficher le contenu correspondant
            panes.forEach(pane => {
                pane.style.display = 'none';
                pane.classList.remove('active');
            });

            const targetPane = document.getElementById(`tab-${tabId}`);
            if (targetPane) {
                targetPane.style.display = 'block';
                targetPane.classList.add('active');
            }
        });
    });
}

function switchTab(tabName) {
    const tab = document.querySelector(`[data-tab="${tabName}"]`);
    if (tab) tab.click();
}

// Gestion du formulaire
function showFormError(message) {
    const box = document.getElementById('alert-form-error');
    if (!box) return;
    box.textContent = message || '';
    box.style.display = message ? 'block' : 'none';
}

function selectCondition(condition) {
    document.querySelectorAll('.condition-btn').forEach(b => b.classList.toggle('selected', b.dataset.condition === condition));
    document.getElementById('alert-condition').value = condition || '';
    const unit = document.getElementById('threshold-unit');
    if (unit) unit.textContent = (condition || '').endsWith('_pct') ? '(en %)' : '';
    showFormError('');
}

function resetAlertForm() {
    document.getElementById('create-alert-form').reset();
    selectCondition('');
    document.getElementById('indicator-id').disabled = true;
    currentAlertId = null;
    showFormError('');
}

function initForm() {
    const form = document.getElementById('create-alert-form');
    const conditionButtons = document.querySelectorAll('.condition-btn');
    const indicatorTypeSelect = document.getElementById('indicator-type');
    const indicatorIdSelect = document.getElementById('indicator-id');

    document.querySelectorAll('#open-account-alerts, #open-account-alerts-2').forEach(el => el.addEventListener('click', openAccountAlerts));

    // Visiteur : créer une alerte est une fonction de compte (consulter reste ouvert)
    if (!isAuth()) {
        form.style.display = 'none';
        const notice = document.getElementById('create-login-notice');
        if (notice) {
            notice.style.display = 'block';
            document.getElementById('create-login-btn').addEventListener('click', () => askLogin());
        }
        return;
    }

    // Gestion des boutons de condition
    conditionButtons.forEach(btn => btn.addEventListener('click', function() { selectCondition(this.dataset.condition); }));

    // Chargement des indicateurs par type
    indicatorTypeSelect.addEventListener('change', async function() {
        const type = this.value;
        indicatorIdSelect.disabled = !type;

        if (type) {
            await loadIndicatorsByType(type);
        }
    });

    // Soumission du formulaire
    form.addEventListener('submit', async function(e) {
        e.preventDefault();
        showFormError('');

        // Le champ caché « condition » n'est jamais contrôlé par le navigateur : sans ce test, une alerte sans condition
        // était créée puis ne se déclenchait jamais (c'était le cas de l'alerte « OR » en production)
        const condition = document.getElementById('alert-condition').value;
        if (!condition) { showFormError("Choisissez une condition de déclenchement (supérieur à, inférieur à, hausse %…)."); return; }
        const threshold = parseFloat(document.getElementById('alert-threshold').value);
        if (!Number.isFinite(threshold)) { showFormError('Saisissez un seuil numérique.'); return; }

        const formData = {
            name: document.getElementById('alert-name').value,
            description: document.getElementById('alert-description').value,
            indicator_id: document.getElementById('indicator-id').value,
            condition: condition,
            threshold: threshold,
            // l'e-mail ne se règle plus ici : préférence du compte (MES ALERTES)
            dashboard_notification: document.getElementById('dashboard-notification').checked,
            active: true
        };

        try {
            const method = currentAlertId ? 'PUT' : 'POST';
            const url = currentAlertId ? `${API_BASE}/${currentAlertId}` : API_BASE;

            const response = await fetch(url, {
                method: method,
                credentials: 'same-origin',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(formData)
            });
            if (response.status === 401) { askLogin(); return; }

            const result = await response.json();

            if (result.success) {
                alert(currentAlertId ? 'Alerte mise à jour avec succès' : 'Alerte créée avec succès');
                resetAlertForm();
                switchTab('alerts');
                loadAlertsList();
                loadAlertStats();
            } else {
                showFormError(result.error || "Erreur lors de l'enregistrement de l'alerte");
            }
        } catch (error) {
            console.error('[ALERTS] Erreur soumission formulaire:', error);
            showFormError("Erreur réseau : l'alerte n'a pas été enregistrée.");
        }
    });

    // Bouton annuler
    document.getElementById('cancel-create').addEventListener('click', function() {
        resetAlertForm();
        switchTab('alerts');
    });
}

async function loadIndicatorsByType(type) {
    const select = document.getElementById('indicator-id');
    select.innerHTML = '';
    select.appendChild(new Option('Sélectionner un indicateur...', ''));
    catalogue.data.filter(ind => ind.type === type).forEach(ind => {
        select.appendChild(new Option(ind.label, ind.id));      // new Option : textContent, jamais du HTML
    });
}

// Gestion des actions sur les alertes
async function guardedFetch(url, options) {
    const response = await fetch(url, Object.assign({ credentials: 'same-origin' }, options));
    if (response.status === 401) { askLogin(); return null; }
    const result = await response.json().catch(() => ({}));
    if (!response.ok || !result.success) {
        alert(result.error || 'Action impossible');
        return null;
    }
    return result;
}

function attachAlertActions() {
    // Activer/désactiver
    document.querySelectorAll('.toggle-alert').forEach(btn => {
        btn.addEventListener('click', async function() {
            const alertId = this.dataset.alertId;
            const active = this.dataset.active === 'true';

            try {
                const result = await guardedFetch(`${API_BASE}/${alertId}/toggle`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ active: !active })
                });
                if (result) {
                    loadAlertsList();
                    loadAlertStats();
                }
            } catch (error) {
                console.error('[ALERTS] Erreur toggle:', error);
                alert('Erreur lors de la modification');
            }
        });
    });

    // Modifier
    document.querySelectorAll('.edit-alert').forEach(btn => {
        btn.addEventListener('click', async function() {
            const alertId = this.dataset.alertId;

            try {
                const response = await fetch(`${API_BASE}/${alertId}`, { credentials: 'same-origin' });
                const result = await response.json();

                if (result.success) {
                    const alert = result.data;
                    currentAlertId = alert.id;
                    showFormError('');

                    // Remplir le formulaire
                    document.getElementById('alert-name').value = alert.name;
                    document.getElementById('alert-description').value = alert.description || '';
                    document.getElementById('indicator-type').value = alert.indicator_type;
                    document.getElementById('indicator-id').disabled = false;

                    // Charger les indicateurs pour ce type (un indicateur hérité hors catalogue reste à rechoisir)
                    await loadIndicatorsByType(alert.indicator_type);
                    document.getElementById('indicator-id').value = alert.indicator_id;

                    // Sélectionner la condition (une condition vide héritée reste à choisir)
                    selectCondition(alert.condition);

                    document.getElementById('alert-threshold').value = alert.threshold;
                    document.getElementById('dashboard-notification').checked = alert.dashboard_notification;

                    // Basculer vers l'onglet création
                    switchTab('create');
                }
            } catch (error) {
                console.error('[ALERTS] Erreur édition:', error);
                alert('Erreur lors du chargement de l\'alerte');
            }
        });
    });

    // Supprimer
    document.querySelectorAll('.delete-alert').forEach(btn => {
        btn.addEventListener('click', async function() {
            const alertId = this.dataset.alertId;

            if (confirm('Êtes-vous sûr de vouloir supprimer cette alerte ?')) {
                try {
                    const result = await guardedFetch(`${API_BASE}/${alertId}`, { method: 'DELETE' });
                    if (result) {
                        loadAlertsList();
                        loadAlertStats();
                    }
                } catch (error) {
                    console.error('[ALERTS] Erreur suppression:', error);
                    alert('Erreur lors de la suppression');
                }
            }
        });
    });
}

// Gestion des filtres
function initFilters() {
    // Filtre statut
    document.getElementById('filter-status').addEventListener('change', function() {
        loadAlertsList(this.value);
    });

    // Filtre période alertes déclenchées
    document.getElementById('triggered-period').addEventListener('change', function() {
        loadTriggeredAlerts(parseInt(this.value));
    });
}

// Graphiques des indicateurs
function populateChartIndicatorSelect(alerts) {
    const select = document.getElementById('chart-indicator');
    if (!select) return;

    // Sauvegarder la sélection actuelle
    const currentValue = select.value;

    // Vider les options sauf la première
    while (select.options.length > 1) {
        select.remove(1);
    }

    // Ajouter chaque alerte comme option
    alerts.forEach(alert => {
        const option = document.createElement('option');
        option.value = `${alert.indicator_type}:${alert.indicator_id}`;
        option.textContent = `${alert.name} (${alert.indicator_id}) - Seuil: ${alert.threshold}`;
        option.dataset.threshold = alert.threshold;
        select.appendChild(option);
    });

    // Restaurer la sélection si possible
    if (currentValue && [...select.options].find(opt => opt.value === currentValue)) {
        select.value = currentValue;
    } else if (select.options.length > 1) {
        select.value = select.options[1].value;
    }

    // Charger le graphique pour la sélection courante
    if (select.value) {
        loadChartForSelectedIndicator();
    }
}

async function loadChartForSelectedIndicator() {
    const select = document.getElementById('chart-indicator');
    const value = select.value;
    if (!value) return;

    const [indicatorType, indicatorId] = value.split(':');
    const threshold = select.options[select.selectedIndex]?.dataset.threshold || 0;

    try {
        // Déterminer l'endpoint API historique selon le type
        let endpoint;
        if (indicatorType === 'index' || indicatorType === 'commodity' || indicatorType === 'forex' || indicatorType === 'crypto') {
            // Utiliser l'API internationale ou autre
            endpoint = `/economic/api/international/historical/${indicatorId}?period=1m`;
        } else if (indicatorType === 'macro') {
            // Macro indicateurs - à adapter
            endpoint = `/economic/api/international/historical/${indicatorId}?period=1m`;
        } else {
            console.warn(`Type d'indicateur non supporté pour le graphique: ${indicatorType}`);
            return;
        }

        const response = await fetch(endpoint);
        const result = await response.json();

        if (result.success) {
            drawChart(result.data, parseFloat(threshold));
        } else {
            console.error('Erreur chargement données historiques:', result.error);
        }
    } catch (error) {
        console.error('Erreur chargement graphique:', error);
    }
}

function drawChart(data, threshold) {
    const canvas = document.getElementById('indicator-chart');
    if (!canvas) return;

    // Détruire le graphique existant s'il y en a un
    if (window.indicatorChart instanceof Chart) {
        window.indicatorChart.destroy();
    }

    // Préparer les données
    const labels = data.map(item => new Date(item.date).toLocaleDateString());
    const values = data.map(item => item.close);

    const ctx = canvas.getContext('2d');
    window.indicatorChart = new Chart(ctx, {
        type: 'line',
        data: {
            labels: labels,
            datasets: [{
                label: 'Valeur',
                data: values,
                borderColor: '#3b82f6',
                backgroundColor: 'rgba(59, 130, 246, 0.1)',
                borderWidth: 2,
                fill: true,
                tension: 0.2
            },
            {
                label: 'Seuil d\'alerte',
                data: Array(labels.length).fill(threshold),
                borderColor: '#ef4444',
                borderWidth: 1,
                borderDash: [5, 5],
                fill: false,
                pointRadius: 0
            }]
        },
        options: {
            responsive: true,
            plugins: {
                legend: {
                    position: 'top',
                },
                tooltip: {
                    mode: 'index',
                    intersect: false
                }
            },
            scales: {
                y: {
                    beginAtZero: false
                }
            }
        }
    });
}

// Initialisation du graphique
document.addEventListener('DOMContentLoaded', function() {
    const chartSelect = document.getElementById('chart-indicator');
    if (chartSelect) {
        chartSelect.addEventListener('change', loadChartForSelectedIndicator);
    }
});

// Export pour utilisation globale
window.switchTab = switchTab;
