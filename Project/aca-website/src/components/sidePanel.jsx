import "./sidePanel.css"
import { useState } from "react"
import wrench_img from "../assets/wrench.png"
import checkmark_img from "../assets/checkmark.png"

// TEST PURPOSES ONLY
function TestContainer() {
    const style = {
        display: "flex",
        justifyContent: "center",
        alignItems: "center",
        flexShrink: "0",

        width: "250px",
        height: "50px",
        marginTop: "10px",

        borderStyle: "solid",
        borderWidth: "1px",
        borderColor: "black",
    }

    const styleh = {
        fontSize: "20px",
        margin: "0px",
        fontFamily: "var(--font-ui)",
    }

    return(
        <div style={style}>
            <h3 style={styleh}>TEST CONTAINER</h3>
        </div>
    )
}

function sidePanel() {
    const [content, setContent] = useState(["", "", ""])
    const [title, setTitle] = useState("Unprocessed PDFs")

    function changePage(newTitle) {
        if (newTitle=="Unproccessed PDFs") {
            setTitle("Unproccessed PDFs")
            setContent(["", "", "", ""]) // Should be updated with the correct contents
        } else if (newTitle=="Processed PDFs") {
            setTitle("Processed PDFs")
            setContent(["", ""]) // Should be updated with the correct contents
        }
    }

    return(
        <div className="side-panel-container">
            <div className="side-panel-main-container">
                <div className="side-panel-title-container">
                    <h1>{title}</h1>
                </div>
                <div className="side-panel-content-container">
                    {content.map((index, item) => {
                        return(<TestContainer key={index}/>) // SHOULD BE CHANGED WITH THE CORRECT COMPONENT
                    })}
                </div>
            </div>
            <div className="side-panel-icon-container">
                <button className="side-panel-icon-button" onClick={() => changePage("Unproccessed PDFs")}>
                    <img className="side-panel-icon-image" src={wrench_img} alt="" />
                </button>
                <button className="side-panel-icon-button" onClick={() => changePage("Processed PDFs")}>
                    <img className="side-panel-icon-image" src={checkmark_img} alt="" />
                </button>
            </div>
        </div>
    )
}

export default sidePanel