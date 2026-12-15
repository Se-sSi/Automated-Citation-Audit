import "./referencesOutput.css"
import { useState, useEffect } from "react"
import x_img from "../assets/x.svg"
import plus_img from "../assets/plus.svg"
import pen_img from "../assets/pen.svg"
import save_img from "../assets/save-icon.svg"
import reset_img from "../assets/reset.svg"
import GeneratedValues from "./generatedValues.jsx"
import Legend from "./legend.jsx"
import manual_img from "../assets/Manual.svg"
import { checkResults, saveReferenceList } from "../utils/APICalls.js" 
import {EMPTY_META, COLORS} from "../utils/constants.js" 

// Helper function that tells the color of the references
function getStatusTitleColor(source, correctAuthorsBool, correctYearBool) {
    if (!source) return COLORS.bad;
    if (correctAuthorsBool && correctYearBool) return COLORS.ok;
    return COLORS.warning;
}

// Flag colours
function flagColor(value) {
    if (value === true) return COLORS.ok;
    if (value === false) return COLORS.bad;
    return COLORS.unknown;
}

// Takes the file name and the list directly instead of reading them from localStorage
async function updateRefList(filename, references, amountRefValidated) {
    try {
        await saveReferenceList(filename, references, amountRefValidated);

        // only runs if the save succeeded
        localStorage.setItem("saved", "true");
        localStorage.setItem("activeIds", JSON.stringify({}));
        localStorage.setItem("manual-input", JSON.stringify({}));
    } catch (err) {
        console.error("Save failed:", err);
        alert("Could not save the reference list");
    }
}

function localStorageTrack(storage_id, refId, field){
    let activeFields = JSON.parse(localStorage.getItem(storage_id));
    if(!activeFields.hasOwnProperty(refId)){
        activeFields[refId] = {};
    }
    activeFields[refId][field] = true;
    localStorage.setItem(storage_id, JSON.stringify(activeFields));
}

function getActiveKey(item){  
    let activeItem = !!item.genMetaData ? item.genMetaData : item.metaData;
    const keys = Object.keys(activeItem);
    let filteredMeta = {};
    let active = JSON.parse(localStorage.getItem("activeIds"));
    let hasActive = active.hasOwnProperty(item.id);

    function metaDataAddModified(key){
        filteredMeta[key] = item.metaData[key];
        localStorageTrack("manual-input", item.id, key)
    }

    keys.forEach(key => {
        if(hasActive && active[item.id].hasOwnProperty(key)){
            filteredMeta[key] = item.metaData[key]
        }
        else if(typeof item.metaData[key] == 'string'){
            if(item.metaData[key] !== ""){
                metaDataAddModified(key);
            }
            else{
                filteredMeta[key] = item.genMetaData[key];
            }
        }
        else if(item.metaData[key] != null){
            metaDataAddModified(key);
        }
        else{
            filteredMeta[key] = item.genMetaData[key];
        }
    });
    filteredMeta.id = item.id;
    return filteredMeta;
}

// Text edit
function EditableText({ value, editMode, placeholder, onChange, isHyperlink=false }) {
    if (!editMode && isHyperlink && value) return <span><a href={value} target="_blank">{value || "-"}</a></span>;
    if (!editMode) return <span>{value || "-"}</span>;
    return (
        <>
            <input
                className="reference-input"
                value={value ?? ""}
                placeholder={placeholder}
                onChange={(e) => onChange(e.target.value)}
            />
        </>

    );
}

// Two buttons correct or incorrect.
function CorrectToggle({ value, onChange }) {
    return (
        <span className="correct-toggle">
            <button
                type="button"
                className={value === true ? "correct-toggle-active-yes" : ""}
                onClick={() => onChange(value === true ? null : true)}
            >✓</button>
            <button
                type="button"
                className={value === false ? "correct-toggle-active-no" : ""}
                onClick={() => onChange(value === false ? null : false)}
            >✗</button>
        </span>
    )
}

// This is a custom hook for synchronazation with localstorage
// https://www.geeksforgeeks.org/reactjs/managing-local-storage-session-storage-using-react-hooks/
export const UseLocalStorage = (key, initialValue) => {
    const [value, setValue] = useState(() => {
        const storedValue = localStorage.getItem(key);
        if (storedValue){
            return JSON.parse(storedValue)
        }
        return initialValue;
    });
    useEffect(() => {
        localStorage.setItem(key, JSON.stringify(value));
    }, [key, value]);

    return [value, setValue];
};

// Reference jsx object inside the references window
// IMPORTANT: For future developers or LLMS, activeIds in localstorage controll wether or genMetadata is selected or not.
function ReferenceItem({ item, editMode, onFieldChange, onReset}) {
    const meta = getActiveKey(item);
    let manualInput = JSON.parse(localStorage.getItem("manual-input"));
    let referenceManualInputExists = manualInput.hasOwnProperty(item.id);

    async function resetReference(id) {
        try{
            if(confirm("Reset values to what has been extracted?")){
                let references = JSON.parse(localStorage.getItem("content"));
                let index = 0; 
                while(!(references[index]["id"] === id) && index != references.length)
                    index += 1;
                if(index != references.length){
                    onReset(id, EMPTY_META);
                    let active = JSON.parse(localStorage.getItem("activeIds"));
                    delete manualInput[id];
                    delete active[id];
                    localStorage.setItem("activeIds", JSON.stringify(active));
                    localStorage.setItem("manual-input", JSON.stringify(manualInput));
                }
            }
        }
        catch (err) {
            console.error("Save failed:", err);
            alert("Could not save the reference list");
        }

    }
    
    //  DEPENDENT ON JSON STRUCTURE CHANGE
    function fastCorrectToggle(id, bool){
        let references = JSON.parse(localStorage.getItem("content"));
        let index = 0; 
        while(!(references[index]["id"] === id) && index != references.length)
            index += 1;
        if(index != references.length){
            item["correctAuthorsBool"] = bool;
            item["correctYearBool"] = bool;
            onReset(id, item);
        }
    }

    return (
        <div className="reference-output-container">
            <div className="reference-output-name-container">
                <p className="reference-line">
                    {referenceManualInputExists && manualInput[item.id]["name"] ? (<span className="reference-modified"><img src={manual_img} className="icon-box"></img></span>):null}
                    <strong style={{ color: getStatusTitleColor(meta.source, meta.correctAuthorsBool, meta.correctYearBool) }}>
                        {item.id}
                    </strong>
                    <span>:</span>
                    <EditableText
                        value={meta.name}
                        editMode={editMode}
                        placeholder="Name"
                        onChange={(v) => onFieldChange(item.id, "name", v)}
                    />
                </p>
            </div>
            <div className="reference-output-metadata-container">
                <p className="reference-line">
                {referenceManualInputExists && manualInput[item.id]["source"] ? (<span className="reference-modified"><img src={manual_img} className="icon-box"></img></span>):null}
                    <strong className="reference-label" style={{ color: meta.source ? "green" : "red" }}>Source</strong>
                    <span>:</span>
                    <EditableText
                        value={meta.source}
                        editMode={editMode}
                        placeholder="Source"
                        onChange={(v) => onFieldChange(item.id, "source", v)}
                        isHyperlink={true}
                    />
                </p>
                <p className="reference-line">
                {referenceManualInputExists && (manualInput[item.id]["correctAuthorsBool"] || manualInput[item.id]["authors"]) ? (<span className="reference-modified"><img src={manual_img} className="icon-box"></img></span>):null}
                    <strong className="reference-label" style={{ color: flagColor(meta.correctAuthorsBool) }}>Author</strong>
                    <span>:</span>
                    <EditableText
                        value={meta.authors}
                        editMode={editMode}
                        placeholder="Authors"
                        onChange={(v) => onFieldChange(item.id, "authors", v)}
                    />
                    {editMode && (
                        <CorrectToggle
                            value={meta.correctAuthorsBool}
                            onChange={(v) => onFieldChange(item.id, "correctAuthorsBool", v)}
                        />
                    )}
                </p>
                <p className="reference-line">
                {referenceManualInputExists && (manualInput[item.id]["year"]  || manualInput[item.id]["correctYearBool"]) ? (<span className="reference-modified"><img src={manual_img} className="icon-box"></img></span>):null}
                    <strong className="reference-label" style={{ color: flagColor(meta.correctYearBool) }}>Year</strong>
                    <span>:</span>
                    <EditableText
                        value={meta.year}
                        editMode={editMode}
                        placeholder="Year"
                        onChange={(v) => onFieldChange(item.id, "year", v)}
                    />
                    {editMode && (
                        <CorrectToggle
                            value={meta.correctYearBool}
                            onChange={(v) => onFieldChange(item.id, "correctYearBool", v)}
                      />
                    )}
                </p>
                <p className="reference-line">
                {referenceManualInputExists && manualInput[item.id]["venue"] ? (<span className="reference-modified"><img src={manual_img} className="icon-box"></img></span>):null}
                    <strong className="reference-label" style={{ color: flagColor(null) }}>Venue</strong>
                    <span>:</span>
                    <EditableText
                        value={meta.venue}
                        editMode={editMode}
                        placeholder="Venue"
                        onChange={(v) => onFieldChange(item.id, "venue", v)}
                    />
                </p>
                <p className="reference-line">
                {referenceManualInputExists && manualInput[item.id]["rawText"] ? (<span className="reference-modified"><img src={manual_img} className="icon-box"></img></span>):null}
                    <strong className="reference-label" style={{ color: flagColor(null) }}>Raw Text</strong>
                    <span>:</span>
                    <EditableText
                        value={meta.rawText}
                        editMode={editMode}
                        placeholder="Raw Text"
                        onChange={(v) => onFieldChange(item.id, "rawText", v)}
                    />
                </p>
                <GeneratedValues manual={item.metaData} generated={item.genMetaData} />


                {editMode && (
                <div>
                    <button className="reset-button" onClick={() => resetReference(item.id)}><img src={reset_img}></img><span className="reset-button-text">Reset</span></button>
                    <div className="fast-correct">
                        <div className="fast-correct-container">
                            <button id="accept"><span className="correct-toggle" onClick={() => fastCorrectToggle(item.id, true)}>✓ Accept</span></button>
                            <button id="reject"><span className="correct-toggle" onClick={() => fastCorrectToggle(item.id, false)}>✗ Reject</span></button>
                        </div>
                    </div>
                </div>)}
           
            </div>
        </div>
    )
}


// Counted locally so it updates while editing
function countValidated(localStorageValue){
    const validated = localStorageValue.filter((item) => {
        const m = getActiveKey(item);
        return m.correctAuthorsBool && m.correctYearBool;
    }).length;
    return validated;
}

// This is the jsx component for the references window
function ReferencesOutput({ filename = "No_name.pdf", exit_func }) {
    const [localStorageValue, setLocalStorageValue] = UseLocalStorage("content", []);
    const [editMode, setEditMode] = useState(false);

    // Adds an empty reference at the end and switches to edit mode so it can be filled in
    function add_empty_reference() {
        setEditMode(true);
        setLocalStorageValue((prev) => [
            ...prev,
            {
                id: `r${prev.length + 1}`,
                metaData: { ...EMPTY_META },
                genMetaData: { ...EMPTY_META }
            }
        ]);
        localStorage.setItem("saved", false);
    }

    // Updates one field of one reference.
    // Changes always go into metaData (manual input), so genMetaData keeps what the tool generated.
    function handleFieldChange(refId, field, value) {
        setLocalStorageValue((prev) =>
            prev.map((item) => {
                if (item.id !== refId) return item;
                return { ...item, "metaData": { ...item["metaData"], [field]: value }};
            })
        );
        localStorage.setItem("saved", false);
        localStorageTrack("activeIds", refId, field);
    }


    function resetReference(refId, value) {
        setLocalStorageValue((prev) =>
            prev.map((item) => {
                if (item.id !== refId) return item;
                return { ...item, "metaData": value};
            })
        );
        localStorage.setItem("saved", false);
    }

    // function to fetch content on initial run
    useEffect(() => {
        let cancelled = false;
        // Clear the previous PDF's references so they are not shown for this one
        setLocalStorageValue([]);
        localStorage.setItem("saved", true);
        localStorage.setItem("activeIds", JSON.stringify({}));
        localStorage.setItem("manual-input", JSON.stringify({}));
        checkResults([filename]).then((result) => {
            if (!cancelled && result?.length > 0) {
                // Serealization to store in local storage so that re-rendering works
                setLocalStorageValue(result[0].references);
            }
        });
        return () => { cancelled = true; };
    }, [filename]);

    const validated = countValidated(localStorageValue);

    return(
        <div className="references-blur-container">
            <div className="references-container references-container-bg">
                <div className="references-titlebar-container"/>
            </div>
            <div className="references-container">
                <div className="references-titlebar-container">
                    <div className="references-title-container">
                        <p>{filename}</p>
                    </div>
                    <div className="right-corner-container">
                        <p>{validated}/{localStorageValue.length}</p>
                        <button className="references-close-button" onClick={() => {
                            if(localStorage.getItem("saved") == 'true')
                                exit_func();
                            else if(confirm("Unsaved changes, proceed?")){
                                exit_func();
                            }
                        }}>
                            <img src={x_img} alt="" />
                        </button>
                    </div>
                </div>
                {localStorageValue.length == 0 ? (
                <div className="missing-reference-list">
                    <div>
                    Reference list has not been generated yet
                    </div>
                </div>)
                : null
                }
                <div className="references-content-container">
                    {localStorageValue.map((item) => (
                        <ReferenceItem
                            key={item.id}
                            item={item}
                            editMode={editMode}
                            onFieldChange={handleFieldChange}
                            onReset={resetReference}
                        />
                    ))}
                </div>

                <Legend />
                <div className="references-button-container">
                    <div className="references-button" title="Save" onClick={() => updateRefList(filename, localStorageValue, validated)}>
                        <img src={save_img}></img>
                    </div>
                    <div
                        className={`references-button${editMode ? " references-button-active" : ""}`}
                        title={editMode ? "Leave edit mode" : "Edit"}
                        onClick={() => setEditMode((prev) => !prev)}
                    >
                        <img src={pen_img}></img>
                    </div>
                    <div className="references-button" title="Add reference" onClick={add_empty_reference}>
                        <img src={plus_img}></img>
                    </div>
                    
                </div>
            </div>
        </div>
    )
}

export default ReferencesOutput;

