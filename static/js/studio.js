
const scriptInput = document.getElementById("script");
const wordCount = document.getElementById("wordCount");
const charCount = document.getElementById("charCount");

if (scriptInput) {
    function updateCounter() {
        const text = scriptInput.value.trim();

        const words = text
            ? text.split(/\s+/).filter(Boolean).length
            : 0;

        wordCount.textContent = words;
        charCount.textContent = scriptInput.value.length;
    }

    scriptInput.addEventListener("input", updateCounter);
    updateCounter();
}
