import "./sidePanel.css"

function sidePanel({title = "No title"}) {
    return(
        <div className="side-panel-container">
            <div className="title-container">
                <h1>{title}</h1>
            </div>
        </div>
    )
}

export default sidePanel