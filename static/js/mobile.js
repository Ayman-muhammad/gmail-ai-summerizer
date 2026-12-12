// Mobile menu toggle
document.getElementById('mobileMenuButton').addEventListener('click', function() {
    this.classList.toggle('active');
    document.getElementById('mobileSidebar').classList.toggle('active');
});

// Close sidebar when clicking outside
document.addEventListener('click', function(event) {
    const sidebar = document.getElementById('mobileSidebar');
    const menuButton = document.getElementById('mobileMenuButton');
    
    if (!sidebar.contains(event.target) && !menuButton.contains(event.target)) {
        sidebar.classList.remove('active');
        menuButton.classList.remove('active');
    }
});

// Swipe to close sidebar
let startX = 0;
document.getElementById('mobileSidebar').addEventListener('touchstart', function(e) {
    startX = e.touches[0].clientX;
});

document.getElementById('mobileSidebar').addEventListener('touchmove', function(e) {
    const currentX = e.touches[0].clientX;
    if (startX - currentX > 50) { // Swipe left
        this.classList.remove('active');
        document.getElementById('mobileMenuButton').classList.remove('active');
    }
});