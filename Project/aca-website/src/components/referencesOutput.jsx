import "./referencesOutput.css"
import { useState } from "react"
import x_img from "../assets/x.svg"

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

function getStatusTitleColor(source, correctAuthor, correctYear) {
    if (source === "-") return "red";
    if (correctAuthor && correctYear) return "var(--accent)";
    return "orange";
}

function ReferenceItem(
    {
        id = "r0", 
        name = "No name", 
        source = "-", 
        author = "-", 
        correctAuthor = false, 
        year = "-",
        correctYear = false
    }){
    return(
        <div className="reference-output-container">
            <div className="reference-output-name-container">
                <p><strong style={{color: getStatusTitleColor(source, correctAuthor, correctYear)}}>{id}</strong>: {name}</p>
            </div>
            <div className="reference-output-metadata-container">
                <p><strong style={{color: (source == "-" ? "red": "green")}}>Source</strong> : {source}</p>
                <p><strong style={{color: (correctAuthor ? "green": "red")}}>Author</strong> : {author}</p>
                <p><strong style={{color: (correctYear ? "green": "red")}}>Year</strong> : {year}</p>
            </div>
        </div>
    )
}


function ReferencesOutput({filename = "No_name.pdf", status="0/0", exit_func}) {
    const [content, setContent] = useState("")

    return(
        <div className="references-blur-container">
            <div className="references-container references-container-bg">
                <div className="references-title-container"/>
            </div>
            <div className="references-container">
                <div className="references-title-container">
                    <p>{filename}</p>
                    <div className="right-corner-container">
                        <p>{status}</p>
                        <button className="references-close-button" onClick={exit_func}>
                            <img src={x_img} alt="" />
                        </button>
                    </div>
                    
                </div>
                <div className="references-content-container">
                    <ReferenceItem name="The Illusion of Thinking: Understanding the Strengths and Limitations of Reasoning Models via the Lens of Problem Complexity."/>
                    <ReferenceItem name="The Illusion of Thinking: Understanding the Strengths and Limitations of Reasoning Models via the Lens of Problem Complexity."/>
                    <ReferenceItem name="The Illusion of Thinking: Understanding the Strengths and Limitations of Reasoning Models via the Lens of Problem Complexity."/>
                    <ReferenceItem name="The Illusion of Thinking: Understanding the Strengths and Limitations of Reasoning Models via the Lens of Problem Complexity."/>
                    <ReferenceItem name="The Illusion of Thinking: Understanding the Strengths and Limitations of Reasoning Models via the Lens of Problem Complexity."/>
                    <ReferenceItem name="The Illusion of Thinking: Understanding the Strengths and Limitations of Reasoning Models via the Lens of Problem Complexity."/>
                    <ReferenceItem name="The Illusion of Thinking: Understanding the Strengths and Limitations of Reasoning Models via the Lens of Problem Complexity."/>
                    <ReferenceItem name="The Illusion of Thinking: Understanding the Strengths and Limitations of Reasoning Models via the Lens of Problem Complexity."/>
                    <ReferenceItem name="The Illusion of Thinking: Understanding the Strengths and Limitations of Reasoning Models via the Lens of Problem Complexity."/>
                    
                </div>
            </div>
        </div>
    ) 
}

export default ReferencesOutput