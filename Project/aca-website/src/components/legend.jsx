import manual_img from "../assets/Manual.svg"
import "./legend.css"

function Legend(){
    return (
        <div className="legend-container">
            <div><span className="color-box"></span> Correct</div>
            <div><span className="color-box" style={{backgroundColor:"orange"}}></span> Partially Correct</div>
            <div><span className="color-box" style={{backgroundColor:"red"}}></span>Incorrect</div>
            <div><span className="color-box" style={{backgroundColor:"gray"}}></span>Incorrect</div>
            <div><img src={manual_img} className="icon-box"></img>Manual Input</div>
        </div>
    );
}

export default Legend