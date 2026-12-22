// Dev CLI Console
// Interface simplifiée pour le Dev CLI Agent (process séparé)

function openDevCli() {
    console.log('[DevConsole] openDevCli - redirection vers /dev-cli');
    window.location.href = '/dev-cli/';
}

function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

function safeHTML(strings, ...values) {
    let result = strings[0];
    for (let i = 0; i < values.length; i++) {
        result += escapeHtml(values[i]);
        result += strings[i + 1];
    }
    return result;
}

// Initialisation au chargement
document.addEventListener('DOMContentLoaded', function() {
    console.log('[DevConsole] DOMContentLoaded');

    // Vérifier si le CLI agent est disponible
    fetch('/dev-cli/status')
        .then(r => {
            // 404 hors session super-admin : ne pas afficher le bouton
            if (!r.ok) throw new Error('HTTP ' + r.status);
            return r.json();
        })
        .then(data => {
            // Afficher le FAB si le module est disponible
            const fab = document.getElementById('dev-cli-fab');
            if (fab) {
                fab.classList.remove('hidden');
                console.log('[DevConsole] Dev CLI Agent disponible');
            }
        })
        .catch(err => console.log('[DevConsole] Dev CLI Agent non disponible'));
});

console.log('[DevConsole] Module chargé');
