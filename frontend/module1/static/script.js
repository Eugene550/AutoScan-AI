const form = document.getElementById("inspectionForm");
const statusBox = document.getElementById("status");
const submitButton = form.querySelector("button[type='submit']");

const zones = ["front", "left", "right", "rear", "upper"];

form.addEventListener("submit", async function (event) {
    event.preventDefault();

    const formData = new FormData(form);

    for (const zone of zones) {
        const video = formData.get(zone);

        if (!video || video.size === 0) {
            statusBox.textContent =
                "Please upload a video for the " + zone + " zone.";
            statusBox.style.color = "red";
            return;
        }
    }

    submitButton.disabled = true;
    submitButton.textContent = "Processing...";
    statusBox.style.color = "#2563eb";
    statusBox.textContent = "Processing vehicle videos. Please wait...";

    try {
        const response = await fetch("/inspect", {
            method: "POST",
            body: formData
        });

        const result = await response.json();

        if (!response.ok) {
            throw new Error(result.message || "Processing failed.");
        }

        statusBox.style.color = "#15803d";

        statusBox.innerHTML = `
            <h2>Preprocessing Results</h2>

            <p>Video preprocessing completed successfully!</p>

            <p><strong>Total Accepted Frames:</strong>
                ${Number(result.total_frames)}</p>

            <p><strong>Total Rejected Frames:</strong>
                ${Number(result.total_rejected)}</p>

            <table class="results-table">
                <thead>
                    <tr>
                        <th>Vehicle Zone</th>
                        <th>Accepted</th>
                        <th>Rejected</th>
                    </tr>
                </thead>
                <tbody>
                    ${zones.map(zone => {
                        const item = result.results.find(
                            r => r.zone === zone
                        );
                        return `
                            <tr>
                                <td>${zone.toUpperCase()}</td>
                                <td>${Number(item.accepted)}</td>
                                <td>${Number(item.rejected)}</td>
                            </tr>
                        `;
                    }).join("")}
                </tbody>
            </table>

            <p>Image Resolution: 640 x 640</p>
            <p>Target Extraction Rate: 2 FPS</p>
            <p>Ready for AI model integration.</p>
        `;

    } catch (error) {
        statusBox.style.color = "red";
        statusBox.textContent = "Error: " + error.message;

    } finally {
        submitButton.disabled = false;
        submitButton.textContent = "Start AI Inspection";
    }
});