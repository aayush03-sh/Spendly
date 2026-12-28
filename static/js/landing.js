// "See how it works" video modal on the landing page

const videoModal = document.getElementById("video-modal");
const videoFrame = document.getElementById("video-modal-frame");

document.getElementById("open-video-modal").addEventListener("click", (event) => {
    event.preventDefault();
    videoFrame.src = videoFrame.dataset.src;
    videoModal.showModal();
});

document.getElementById("close-video-modal").addEventListener("click", () => {
    videoModal.close();
});

// The content fills the dialog, so a click on the dialog itself is outside it
videoModal.addEventListener("click", (event) => {
    if (event.target === videoModal) videoModal.close();
});

// Runs however the modal closes (button, outside click or Esc).
// Removing the src unloads the player, which stops the video.
videoModal.addEventListener("close", () => {
    videoFrame.removeAttribute("src");
});
