import {COLORS} from "../utils/constants.js"
import "./sidePanelTabs.css"

function SidePanelTabs({ pageSetFunc, setPage }) {
    const highlightedStyle = {
        borderWidth: "2px 2px 2px 4px",
        transform: "translateX(-10px)",
    }

    return (
        <div className="reference-output-sidetabs-container">
            <button style={(setPage == 0 ? highlightedStyle : undefined)} className="reference-output-sidetab" onClick={() => pageSetFunc(0)}>
                <p style={{color: COLORS.bad}}>Incorrect</p>
            </button>
            <button style={(setPage == 1 ? highlightedStyle : undefined)} className="reference-output-sidetab" onClick={() => pageSetFunc(1)}>
                <p style={{color: COLORS.ok}}>Correct</p>
            </button>
            <button style={(setPage == 2 ? highlightedStyle : undefined)} className="reference-output-sidetab" onClick={() => pageSetFunc(2)}>
                <p>All</p>
            </button>
        </div>
    )
}

export default SidePanelTabs