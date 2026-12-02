
const startButton = document.getElementById("startButton");
const notice = document.getElementById("notice");

startButton.addEventListener("click", function () {
    notice.textContent =
        "Your News Studio login system will be available in the next development step.";

    notice.style.color = "#ff72b7";
});
