// Add and edit expense forms: a double-click must not submit the form twice

const expenseForm = document.getElementById("expense-form");
const submitButton = expenseForm.querySelector("button[type=submit]");

// Only fires once the browser's own checks pass, so the button stays usable until then
expenseForm.addEventListener("submit", () => {
    submitButton.disabled = true;
});

// The Back button can restore the page exactly as it was left, with the button disabled
window.addEventListener("pageshow", () => {
    submitButton.disabled = false;
});
