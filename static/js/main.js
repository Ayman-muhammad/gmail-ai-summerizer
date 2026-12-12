// ======================= //
// CONFIGURATION & CONSTANTS
// ======================= //
const CONFIG = {
    API_BASE_URL: '/api/v1',
    CSRF_TOKEN: document.querySelector('meta[name="csrf-token"]')?.getAttribute('content') || '',
    APP_NAME: document.title,
    FEATURES: {
        SUBSCRIPTIONS: window.enableSubscriptions || false,
        ADS: window.enableAds || false,
        AI_LEARNING: true
    }
};

// ======================= //
// UTILITY FUNCTIONS
// ======================= //
class Utils {
    static debounce(func, wait, immediate = false) {
        let timeout;
        return function executedFunction(...args) {
            const later = () => {
                timeout = null;
                if (!immediate) func.apply(this, args);
            };
            const callNow = immediate && !timeout;
            clearTimeout(timeout);
            timeout = setTimeout(later, wait);
            if (callNow) func.apply(this, args);
        };
    }

    static throttle(func, limit) {
        let inThrottle;
        return function(...args) {
            if (!inThrottle) {
                func.apply(this, args);
                inThrottle = true;
                setTimeout(() => inThrottle = false, limit);
            }
        };
    }

    static formatDate(dateString) {
        const date = new Date(dateString);
        return new Intl.DateTimeFormat('en-US', {
            year: 'numeric',
            month: 'short',
            day: 'numeric',
            hour: '2-digit',
            minute: '2-digit'
        }).format(date);
    }

    static formatNumber(number) {
        return new Intl.NumberFormat('en-US').format(number);
    }

    static sanitizeHTML(str) {
        const temp = document.createElement('div');
        temp.textContent = str;
        return temp.innerHTML;
    }

    static generateId(prefix = '') {
        return `${prefix}_${Date.now()}_${Math.random().toString(36).substr(2, 9)}`;
    }

    static copyToClipboard(text) {
        return navigator.clipboard.writeText(text).then(() => {
            this.showToast('Copied to clipboard!', 'success');
            return true;
        }).catch(() => {
            this.showToast('Failed to copy', 'error');
            return false;
        });
    }

    static showToast(message, type = 'info', duration = 5000) {
        this.hideToast(); // Remove existing toasts
        
        const toast = document.createElement('div');
        toast.className = `toast toast-${type}`;
        toast.innerHTML = `
            <div class="toast-content">
                <i class="fas fa-${this.getToastIcon(type)}"></i>
                <span>${this.sanitizeHTML(message)}</span>
            </div>
            <button class="toast-close" onclick="this.parentElement.remove()">
                <i class="fas fa-times"></i>
            </button>
        `;
        
        document.body.appendChild(toast);
        
        // Animate in
        setTimeout(() => toast.classList.add('show'), 100);
        
        // Auto remove
        if (duration > 0) {
            setTimeout(() => this.hideToast(toast), duration);
        }
        
        return toast;
    }

    static hideToast(toastElement = null) {
        if (toastElement) {
            toastElement.classList.remove('show');
            setTimeout(() => toastElement.remove(), 300);
        } else {
            document.querySelectorAll('.toast').forEach(toast => {
                toast.classList.remove('show');
                setTimeout(() => toast.remove(), 300);
            });
        }
    }

    static getToastIcon(type) {
        const icons = {
            success: 'check-circle',
            error: 'exclamation-circle',
            warning: 'exclamation-triangle',
            info: 'info-circle'
        };
        return icons[type] || 'info-circle';
    }

    static async makeAPIRequest(endpoint, options = {}) {
        const url = endpoint.startsWith('http') ? endpoint : `${CONFIG.API_BASE_URL}${endpoint}`;
        
        const defaultOptions = {
            headers: {
                'Content-Type': 'application/json',
                'X-CSRF-Token': CONFIG.CSRF_TOKEN
            },
            credentials: 'same-origin'
        };

        const config = {
            ...defaultOptions,
            ...options,
            headers: {
                ...defaultOptions.headers,
                ...options.headers
            }
        };

        try {
            this.showLoading();
            const response = await fetch(url, config);
            const data = await response.json();

            if (!response.ok) {
                throw new Error(data.error || `HTTP error! status: ${response.status}`);
            }

            return data;
        } catch (error) {
            console.error('API Request failed:', error);
            this.showToast(error.message || 'Request failed', 'error');
            throw error;
        } finally {
            this.hideLoading();
        }
    }
}

// ======================= //
// LOADING MANAGEMENT
// ======================= //
class LoadingManager {
    constructor() {
        this.loadingOverlay = document.getElementById('loadingOverlay');
        this.requestCount = 0;
    }

    show() {
        this.requestCount++;
        if (this.loadingOverlay) {
            this.loadingOverlay.classList.add('show');
        }
    }

    hide() {
        this.requestCount = Math.max(0, this.requestCount - 1);
        if (this.requestCount === 0 && this.loadingOverlay) {
            this.loadingOverlay.classList.remove('show');
        }
    }

    async withLoading(promise) {
        this.show();
        try {
            const result = await promise;
            return result;
        } finally {
            this.hide();
        }
    }
}

// ======================= //
// MODAL MANAGEMENT
// ======================= //
class ModalManager {
    constructor() {
        this.currentModal = null;
        this.init();
    }

    init() {
        // Close modal on backdrop click
        document.addEventListener('click', (e) => {
            if (e.target.classList.contains('modal')) {
                this.closeCurrent();
            }
        });

        // Close modal on Escape key
        document.addEventListener('keydown', (e) => {
            if (e.key === 'Escape' && this.currentModal) {
                this.closeCurrent();
            }
        });
    }

    open(modalId) {
        this.closeCurrent();
        
        const modal = document.getElementById(modalId);
        if (modal) {
            modal.classList.add('show');
            this.currentModal = modal;
            
            // Focus trap
            this.trapFocus(modal);
            
            // Dispatch event
            modal.dispatchEvent(new CustomEvent('modal:open'));
        }
    }

    closeCurrent() {
        if (this.currentModal) {
            this.currentModal.classList.remove('show');
            this.currentModal.dispatchEvent(new CustomEvent('modal:close'));
            this.currentModal = null;
        }
    }

    trapFocus(modal) {
        const focusableElements = modal.querySelectorAll(
            'button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])'
        );
        const firstElement = focusableElements[0];
        const lastElement = focusableElements[focusableElements.length - 1];

        modal.addEventListener('keydown', function trapHandler(e) {
            if (e.key !== 'Tab') return;

            if (e.shiftKey) {
                if (document.activeElement === firstElement) {
                    e.preventDefault();
                    lastElement.focus();
                }
            } else {
                if (document.activeElement === lastElement) {
                    e.preventDefault();
                    firstElement.focus();
                }
            }
        });
    }
}

// ======================= //
// AUTHENTICATION MANAGER
// ======================= //
class AuthManager {
    constructor() {
        this.isAuthenticated = !!window.currentUser;
        this.user = window.currentUser || null;
        this.init();
    }

    init() {
        // Check session status periodically
        setInterval(() => this.checkSession(), 5 * 60 * 1000); // Every 5 minutes
    }

    async checkSession() {
        try {
            const response = await Utils.makeAPIRequest('/auth/session/refresh');
            if (response.user) {
                this.user = response.user;
                this.isAuthenticated = true;
            }
        } catch (error) {
            console.warn('Session check failed:', error);
        }
    }

    async logout() {
        try {
            await Utils.makeAPIRequest('/auth/logout', { method: 'POST' });
            window.location.href = '/';
        } catch (error) {
            console.error('Logout failed:', error);
            window.location.href = '/';
        }
    }

    requireAuth() {
        if (!this.isAuthenticated) {
            window.location.href = '/auth/login';
            return false;
        }
        return true;
    }

    requireSubscription() {
        if (!this.isAuthenticated) {
            this.requireAuth();
            return false;
        }

        if (!this.user?.subscription?.is_active) {
            Utils.showToast('Subscription required for this feature', 'warning');
            return false;
        }

        return true;
    }
}

// ======================= //
// AI SUMMARIZATION MANAGER
// ======================= //
class AISummarizationManager {
    constructor() {
        this.isProcessing = false;
        this.init();
    }

    init() {
        // Initialize event listeners for AI features
        this.bindEvents();
    }

    bindEvents() {
        // Summarize button events
        document.addEventListener('click', (e) => {
            if (e.target.matches('[data-action="summarize"]')) {
                this.handleSummarize(e);
            }
            
            if (e.target.matches('[data-action="summarize-batch"]')) {
                this.handleBatchSummarize(e);
            }
        });

        // Feedback events
        document.addEventListener('click', (e) => {
            if (e.target.matches('[data-feedback]')) {
                this.handleFeedback(e);
            }
        });
    }

    async handleSummarize(event) {
        if (!authManager.requireAuth()) return;
        
        const button = event.target;
        const emailId = button.dataset.emailId;
        
        if (!emailId) {
            Utils.showToast('No email selected', 'error');
            return;
        }

        this.setProcessingState(button, true);

        try {
            const result = await Utils.makeAPIRequest('/api/summarize', {
                method: 'POST',
                body: JSON.stringify({ email_ids: [emailId] })
            });

            this.displaySummary(result.summaries[0]);
            Utils.showToast('Email summarized successfully!', 'success');

        } catch (error) {
            console.error('Summarization failed:', error);
        } finally {
            this.setProcessingState(button, false);
        }
    }

    async handleBatchSummarize(event) {
        if (!authManager.requireAuth()) return;
        
        const button = event.target;
        const emailIds = this.getSelectedEmailIds();
        
        if (emailIds.length === 0) {
            Utils.showToast('Please select emails to summarize', 'warning');
            return;
        }

        this.setProcessingState(button, true);

        try {
            const result = await Utils.makeAPIRequest('/api/summarize', {
                method: 'POST',
                body: JSON.stringify({ email_ids: emailIds })
            });

            this.displayBatchSummaries(result.summaries);
            Utils.showToast(`Summarized ${result.summaries.length} emails!`, 'success');

        } catch (error) {
            console.error('Batch summarization failed:', error);
        } finally {
            this.setProcessingState(button, false);
        }
    }

    async handleFeedback(event) {
        const button = event.target;
        const summaryId = button.dataset.summaryId;
        const feedback = button.dataset.feedback; // 'helpful' or 'not-helpful'
        const rating = button.dataset.rating; // 1-5 for stars

        if (!summaryId) return;

        this.setProcessingState(button, true);

        try {
            await Utils.makeAPIRequest('/api/learn', {
                method: 'POST',
                body: JSON.stringify({
                    summary_id: summaryId,
                    feedback: feedback,
                    rating: rating,
                    type: 'user_feedback'
                })
            });

            this.updateFeedbackUI(button, feedback);
            Utils.showToast('Thanks for your feedback! AI is learning...', 'success');

        } catch (error) {
            console.error('Feedback submission failed:', error);
        } finally {
            this.setProcessingState(button, false);
        }
    }

    setProcessingState(element, isProcessing) {
        if (isProcessing) {
            element.disabled = true;
            element.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Processing...';
        } else {
            element.disabled = false;
            element.innerHTML = element.dataset.originalText || element.textContent;
        }
    }

    getSelectedEmailIds() {
        const checkboxes = document.querySelectorAll('.email-checkbox:checked');
        return Array.from(checkboxes).map(cb => cb.dataset.emailId);
    }

    displaySummary(summary) {
        const summaryElement = document.querySelector(`[data-summary-id="${summary.id}"]`);
        if (summaryElement) {
            summaryElement.innerHTML = `
                <div class="ai-summary">
                    <div class="summary-header">
                        <i class="fas fa-robot"></i>
                        <span>AI Summary</span>
                        <div class="summary-actions">
                            <button class="btn btn-sm" onclick="aiManager.regenerateSummary('${summary.id}')">
                                <i class="fas fa-redo"></i>
                            </button>
                        </div>
                    </div>
                    <div class="summary-content">${Utils.sanitizeHTML(summary.ai_summary)}</div>
                    ${this.renderActionItems(summary.action_items)}
                    ${this.renderFeedbackButtons(summary.id)}
                </div>
            `;
        }
    }

    displayBatchSummaries(summaries) {
        summaries.forEach(summary => this.displaySummary(summary));
    }

    renderActionItems(actionItems) {
        if (!actionItems || actionItems.length === 0) return '';
        
        return `
            <div class="action-items">
                <div class="action-items-header">
                    <i class="fas fa-bolt"></i>
                    <span>Action Items</span>
                </div>
                <ul class="action-items-list">
                    ${actionItems.map(item => `
                        <li class="action-item">
                            <i class="fas fa-check-circle"></i>
                            <span>${Utils.sanitizeHTML(item)}</span>
                        </li>
                    `).join('')}
                </ul>
            </div>
        `;
    }

    renderFeedbackButtons(summaryId) {
        return `
            <div class="feedback-buttons">
                <span>Was this helpful?</span>
                <button class="btn btn-sm btn-success" 
                        data-feedback="helpful" 
                        data-summary-id="${summaryId}">
                    <i class="fas fa-thumbs-up"></i> Yes
                </button>
                <button class="btn btn-sm btn-danger" 
                        data-feedback="not-helpful" 
                        data-summary-id="${summaryId}">
                    <i class="fas fa-thumbs-down"></i> No
                </button>
            </div>
        `;
    }

    updateFeedbackUI(button, feedback) {
        const buttons = button.parentElement.querySelectorAll('button');
        buttons.forEach(btn => btn.disabled = true);
        
        if (feedback === 'helpful') {
            button.innerHTML = '<i class="fas fa-check"></i> Thank you!';
            button.classList.add('btn-success');
        } else {
            button.innerHTML = '<i class="fas fa-times"></i> Noted';
            button.classList.add('btn-danger');
        }
    }

    async regenerateSummary(summaryId) {
        if (!authManager.requireAuth()) return;

        try {
            const result = await Utils.makeAPIRequest(`/api/summarize/${summaryId}/regenerate`, {
                method: 'POST'
            });

            this.displaySummary(result.summary);
            Utils.showToast('Summary regenerated!', 'success');

        } catch (error) {
            console.error('Regeneration failed:', error);
        }
    }
}

// ======================= //
// MONETIZATION MANAGER
// ======================= //
class MonetizationManager {
    constructor() {
        this.stripe = null;
        this.init();
    }

    async init() {
        if (CONFIG.FEATURES.SUBSCRIPTIONS) {
            await this.loadStripe();
        }
    }

    async loadStripe() {
        // Stripe would be loaded here in production
        console.log('Stripe loading initialized');
    }

    async handleSubscription(planId) {
        if (!authManager.requireAuth()) return;

        try {
            const response = await Utils.makeAPIRequest('/billing/create-checkout-session', {
                method: 'POST',
                body: JSON.stringify({ plan_id: planId })
            });

            if (response.sessionId) {
                // Redirect to Stripe Checkout
                window.location.href = response.checkoutUrl;
            }

        } catch (error) {
            console.error('Subscription failed:', error);
        }
    }

    async cancelSubscription() {
        if (!confirm('Are you sure you want to cancel your subscription?')) return;

        try {
            await Utils.makeAPIRequest('/billing/cancel-subscription', {
                method: 'POST'
            });

            Utils.showToast('Subscription cancelled successfully', 'success');
            setTimeout(() => window.location.reload(), 2000);

        } catch (error) {
            console.error('Cancellation failed:', error);
        }
    }

    async updateBilling() {
        try {
            const response = await Utils.makeAPIRequest('/billing/create-portal-session', {
                method: 'POST'
            });

            if (response.url) {
                window.location.href = response.url;
            }

        } catch (error) {
            console.error('Billing portal failed:', error);
        }
    }
}

// ======================= //
// PREFERENCES MANAGER
// ======================= //
class PreferencesManager {
    constructor() {
        this.preferences = {};
        this.init();
    }

    init() {
        this.loadPreferences();
        this.bindEvents();
    }

    loadPreferences() {
        // Load from user data or defaults
        this.preferences = window.currentUser?.learning_preferences || {
            summary_style: 'bullet_points',
            detail_level: 'balanced',
            enable_learning: true
        };
    }

    bindEvents() {
        document.addEventListener('submit', (e) => {
            if (e.target.id === 'preferencesForm') {
                e.preventDefault();
                this.savePreferences();
            }
        });
    }

    async savePreferences() {
        if (!authManager.requireAuth()) return;

        const formData = new FormData(document.getElementById('preferencesForm'));
        const preferences = {
            summary_style: formData.get('summary_style'),
            detail_level: formData.get('detail_level'),
            enable_learning: formData.get('enable_learning') === 'on'
        };

        try {
            await Utils.makeAPIRequest('/auth/account', {
                method: 'PUT',
                body: JSON.stringify({ learning_preferences: preferences })
            });

            this.preferences = preferences;
            Utils.showToast('Preferences saved successfully!', 'success');
            modalManager.closeCurrent();

        } catch (error) {
            console.error('Preferences save failed:', error);
        }
    }

    getPreference(key) {
        return this.preferences[key];
    }
}

// ======================= //
// MOBILE MENU MANAGEMENT
// ======================= //
class MobileMenuManager {
    constructor() {
        this.isOpen = false;
        this.init();
    }

    init() {
        this.bindEvents();
    }

    bindEvents() {
        document.addEventListener('click', (e) => {
            if (e.target.matches('.mobile-menu-btn') || e.target.closest('.mobile-menu-btn')) {
                this.toggle();
            }
            
            // Close when clicking outside
            if (this.isOpen && !e.target.closest('.mobile-menu') && !e.target.closest('.mobile-menu-btn')) {
                this.close();
            }
        });
    }

    toggle() {
        this.isOpen ? this.close() : this.open();
    }

    open() {
        document.getElementById('mobileMenu').classList.add('show');
        this.isOpen = true;
        document.body.style.overflow = 'hidden';
    }

    close() {
        document.getElementById('mobileMenu').classList.remove('show');
        this.isOpen = false;
        document.body.style.overflow = '';
    }
}

// ======================= //
// GLOBAL INITIALIZATION
// ======================= //
// Initialize managers
const loadingManager = new LoadingManager();
const modalManager = new ModalManager();
const authManager = new AuthManager();
const aiManager = new AISummarizationManager();
const monetizationManager = new MonetizationManager();
const preferencesManager = new PreferencesManager();
const mobileMenuManager = new MobileMenuManager();

// Attach to window for global access
window.loadingManager = loadingManager;
window.modalManager = modalManager;
window.authManager = authManager;
window.aiManager = aiManager;
window.monetizationManager = monetizationManager;
window.preferencesManager = preferencesManager;
window.mobileMenuManager = mobileMenuManager;

// Override Utils for global access
window.Utils = Utils;
window.showLoading = () => loadingManager.show();
window.hideLoading = () => loadingManager.hide();
window.showToast = Utils.showToast;
window.hideToast = Utils.hideToast;

// ======================= //
// GLOBAL EVENT HANDLERS
// ======================= //
// Modal functions
window.showAccountModal = () => modalManager.open('accountModal');
window.closeAccountModal = () => modalManager.closeCurrent();
window.showPreferencesModal = () => modalManager.open('preferencesModal');
window.closePreferencesModal = () => modalManager.closeCurrent();

// Mobile menu
window.toggleMobileMenu = () => mobileMenuManager.toggle();

// Preferences
window.updatePreferences = (event) => {
    if (event) event.preventDefault();
    preferencesManager.savePreferences();
};

// Account management
window.showDeactivateConfirm = () => {
    if (confirm('Are you sure you want to deactivate your account? This action cannot be undone.')) {
        authManager.deactivateAccount();
    }
};

// Monetization
window.handleSubscription = (planId) => monetizationManager.handleSubscription(planId);
window.cancelSubscription = () => monetizationManager.cancelSubscription();
window.updateBilling = () => monetizationManager.updateBilling();

// ======================= //
// DOCUMENT READY
// ======================= //
document.addEventListener('DOMContentLoaded', function() {
    console.log(`${CONFIG.APP_NAME} - Client-side system initialized`);
    
    // Initialize tooltips
    const tooltips = document.querySelectorAll('[data-tooltip]');
    tooltips.forEach(element => {
        element.addEventListener('mouseenter', showTooltip);
        element.addEventListener('mouseleave', hideTooltip);
    });

    // Add CSS for dynamic elements
    addDynamicStyles();
});

// ======================= //
// DYNAMIC STYLES
// ======================= //
function addDynamicStyles() {
    const styles = `
        .toast {
            position: fixed;
            top: 100px;
            right: 20px;
            background: white;
            border-radius: 8px;
            box-shadow: 0 10px 25px rgba(0,0,0,0.2);
            padding: 16px;
            display: flex;
            align-items: center;
            gap: 12px;
            max-width: 400px;
            transform: translateX(120%);
            transition: transform 0.3s ease;
            z-index: 10000;
        }
        
        .toast.show {
            transform: translateX(0);
        }
        
        .toast-success { border-left: 4px solid #34a853; }
        .toast-error { border-left: 4px solid #ea4335; }
        .toast-warning { border-left: 4px solid #fbbc05; }
        .toast-info { border-left: 4px solid #4285f4; }
        
        .toast-content {
            display: flex;
            align-items: center;
            gap: 8px;
            flex: 1;
        }
        
        .toast-close {
            background: none;
            border: none;
            cursor: pointer;
            padding: 4px;
            border-radius: 4px;
        }
        
        .toast-close:hover {
            background: rgba(0,0,0,0.1);
        }
        
        .ai-summary {
            background: #f8f9fa;
            border: 1px solid #e8eaed;
            border-radius: 8px;
            padding: 16px;
            margin: 16px 0;
        }
        
        .summary-header {
            display: flex;
            align-items: center;
            gap: 8px;
            margin-bottom: 12px;
            font-weight: 600;
            color: #4285f4;
        }
        
        .action-items {
            margin-top: 16px;
            padding-top: 16px;
            border-top: 1px solid #e8eaed;
        }
        
        .action-items-header {
            display: flex;
            align-items: center;
            gap: 8px;
            margin-bottom: 8px;
            font-weight: 600;
            color: #fbbc05;
        }
        
        .action-items-list {
            list-style: none;
            padding: 0;
            margin: 0;
        }
        
        .action-item {
            display: flex;
            align-items: center;
            gap: 8px;
            padding: 4px 0;
            color: #5f6368;
        }
        
        .feedback-buttons {
            display: flex;
            align-items: center;
            gap: 8px;
            margin-top: 12px;
            padding-top: 12px;
            border-top: 1px solid #e8eaed;
            font-size: 14px;
        }
    `;
    
    const styleSheet = document.createElement('style');
    styleSheet.textContent = styles;
    document.head.appendChild(styleSheet);
}

// ======================= //
// TOOLTIP FUNCTIONS
// ======================= //
function showTooltip(e) {
    const tooltipText = e.target.getAttribute('data-tooltip');
    if (!tooltipText) return;
    
    const tooltip = document.createElement('div');
    tooltip.className = 'tooltip';
    tooltip.textContent = tooltipText;
    tooltip.style.cssText = `
        position: absolute;
        background: #333;
        color: white;
        padding: 8px 12px;
        border-radius: 4px;
        font-size: 14px;
        z-index: 1000;
        white-space: nowrap;
        pointer-events: none;
    `;
    
    document.body.appendChild(tooltip);
    
    const rect = e.target.getBoundingClientRect();
    tooltip.style.left = rect.left + 'px';
    tooltip.style.top = (rect.top - tooltip.offsetHeight - 8) + 'px';
    
    e.target._tooltip = tooltip;
}

function hideTooltip(e) {
    if (e.target._tooltip) {
        e.target._tooltip.remove();
        e.target._tooltip = null;
    }
}

console.log("✅ MAIN.JS READY - PROFESSIONAL CLIENT-SIDE SYSTEM BUILT!");
