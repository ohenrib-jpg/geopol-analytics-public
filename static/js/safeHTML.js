/**
 * Fonction de sécurisation HTML pour remplacer innerHTML
 * Empêche les attaques XSS en nettoyant le contenu HTML
 */

/**
 * Échappe les caractères HTML dangereux
 * @param {string} text - Texte à échapper
 * @returns {string} Texte sécurisé
 */
function escapeHtml(text) {
    if (typeof text !== 'string') {
        text = String(text);
    }
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

/**
 * Crée un fragment HTML sécurisé
 * @param {string} html - HTML à sécuriser
 * @returns {string} HTML sécurisé
 */
function safeHTML(html) {
    if (typeof html !== 'string') {
        return '';
    }
    
    // Liste des balises HTML autorisées
    const allowedTags = [
        'div', 'span', 'p', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6',
        'strong', 'em', 'i', 'b', 'u', 'small', 'big',
        'ul', 'ol', 'li', 'dl', 'dt', 'dd',
        'a', 'br', 'hr', 'img', 'figure', 'figcaption',
        'table', 'thead', 'tbody', 'tfoot', 'tr', 'th', 'td',
        'blockquote', 'code', 'pre', 'kbd', 'samp',
        'abbr', 'acronym', 'cite', 'dfn', 'em', 'kbd', 'strong', 'var',
        'mark', 'time', 'progress', 'meter', 'details', 'summary'
    ];
    
    // Liste des attributs autorisés
    const allowedAttributes = [
        'class', 'id', 'title', 'alt', 'href', 'src', 'width', 'height',
        'style', 'data-*', 'aria-*', 'role'
    ];
    
    // Nettoyer les balises non autorisées
    return html.replace(/<([^>]+)>/g, (match, tagContent) => {
        // Vérifier si c'est une balise auto-fermante
        const isSelfClosing = tagContent.endsWith('/');
        const cleanTagContent = isSelfClosing ? tagContent.slice(0, -1) : tagContent;
        
        // Extraire le nom de la balise
        const tagNameMatch = cleanTagContent.match(/^(\w+)/);
        if (!tagNameMatch) {
            return ''; // Balise invalide
        }
        
        const tagName = tagNameMatch[1].toLowerCase();
        
        // Vérifier si la balise est autorisée
        if (!allowedTags.includes(tagName)) {
            return ''; // Balise non autorisée
        }
        
        // Nettoyer les attributs
        let cleanedAttributes = '';
        const attributeMatches = cleanTagContent.match(/\s+(\w+)(?:="([^"]*)")?/g);
        
        if (attributeMatches) {
            attributeMatches.forEach(attrMatch => {
                const attrParts = attrMatch.trim().split('=');
                const attrName = attrParts[0].toLowerCase();
                
                // Vérifier si l'attribut est autorisé
                const isAllowed = allowedAttributes.some(allowed => {
                    if (allowed.endsWith('*')) {
                        return attrName.startsWith(allowed.slice(0, -1));
                    }
                    return attrName === allowed;
                });
                
                if (isAllowed) {
                    cleanedAttributes += ' ' + attrMatch.trim();
                }
            });
        }
        
        // Reconstruire la balise
        const closingSlash = isSelfClosing ? '/' : '';
        return `<${tagName}${cleanedAttributes}${closingSlash}>`;
    });
}

/**
 * Remplace innerHTML par une version sécurisée
 * @param {HTMLElement} element - Élément DOM
 * @param {string} html - HTML à insérer
 */
function setSafeInnerHTML(element, html) {
    if (!element || !(element instanceof HTMLElement)) {
        console.warn('setSafeInnerHTML: Élément invalide');
        return;
    }
    
    try {
        // Créer un conteneur temporaire
        const tempDiv = document.createElement('div');
        tempDiv.innerHTML = safeHTML(html);
        
        // Vider l'élément cible
        element.innerHTML = '';
        
        // Déplacer le contenu sécurisé
        while (tempDiv.firstChild) {
            element.appendChild(tempDiv.firstChild);
        }
    } catch (error) {
        console.error('setSafeInnerHTML: Erreur lors de l\'insertion HTML:', error);
        // En cas d'erreur, utiliser textContent comme fallback
        element.textContent = escapeHtml(html);
    }
}

/**
 * Version sécurisée de textContent pour le texte brut
 * @param {HTMLElement} element - Élément DOM
 * @param {string} text - Texte à insérer
 */
function setSafeTextContent(element, text) {
    if (!element || !(element instanceof HTMLElement)) {
        console.warn('setSafeTextContent: Élément invalide');
        return;
    }
    
    element.textContent = escapeHtml(text);
}

// Exporter les fonctions pour utilisation globale
if (typeof window !== 'undefined') {
    window.escapeHtml = escapeHtml;
    window.safeHTML = safeHTML;
    window.setSafeInnerHTML = setSafeInnerHTML;
    window.setSafeTextContent = setSafeTextContent;
}

// Polyfill pour les anciens navigateurs si nécessaire
if (!String.prototype.replaceAll) {
    String.prototype.replaceAll = function(search, replacement) {
        return this.replace(new RegExp(search, 'g'), replacement);
    };
}