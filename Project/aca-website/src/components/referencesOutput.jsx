import "./referencesOutput.css"
import { useState } from "react"

// API function call for getting results back
async function checkResults(filenames) {
    const baseUrl = "http://localhost:8000/api/check-results"

    const params = new URLSearchParams();
    filenames.forEach((name) => params.append("filenames", name));

    try {
        const res = await fetch(`${baseUrl}?${params}`);
        if (!res.ok) throw new Error(`HTTP error: ${res.status}`);
        const data = await res.json();
        console.log(data);
    } catch (err) {
        console.error("Fetch failed:", err);
    }
}

function ReferenceItem(){
    return(
        <div>

        </div>
    )
}


function ReferencesOutput({filename = "No_name.pdf", status="0/0"}) {
    const [content, setContent] = useState("")

    return(
        <div className="references-blur-container">
            <div className="references-container references-container-bg">
                <div className="references-title-container"/>
            </div>
            <div className="references-container">
                <div className="references-title-container">
                    <p>{filename}</p>
                    <p>{status}</p>
                </div>
                <div className="references-content-container">
                </div>
            </div>
        </div>
    ) 
}

export default ReferencesOutput