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
    if (!source && !correctAuthorsBool && !correctYearBool) return COLORS.bad;
    if (correctAuthorsBool && correctYearBool && source) return COLORS.ok;
    return COLORS.warning;
}

// Flag colours
function flagColor(value) {
    if (value === true) return COLORS.ok;
    if (value === false) return COLORS.bad;
    return COLORS.unknown;
}


/**
 * Compares extracted author names against lookup author names, in any order,
 * to find mismatches. Periods are ignored and single-letter initials are
 * accepted. Comparison is case-sensitive.
 *
 * Each lookup author can only be matched once. The first fitting match is
 * taken, so ambiguous initials can cause a false mismatch.
 *
 * @param {string[]} extractedAuthors - Author names to check.
 * @param {string[]} lookupAuthors - Reference author names to check against.
 * @returns {[number[], number[]]} A two-element array:
 *   [0] indices in extractedAuthors of names with no available match,
 *   [1] indices in lookupAuthors of names not matched by any extracted author.
 */
function mismatchedAuthors(extractedAuthors, lookupAuthors) {
    let incorrectAuthIndex = []
    let missingAuthIndex = []

    for (let i = 0; i < lookupAuthors.length; i++) {
        missingAuthIndex.push(i)
    }

    for (let i = 0; i < extractedAuthors.length; i++) {
        let authFound = false
        for (let j = 0; j < lookupAuthors.length; j++) {
            if (missingAuthIndex.includes(j) && compare2Authors(extractedAuthors[i], lookupAuthors[j])) {
                authFound = true
                missingAuthIndex = missingAuthIndex.filter((value) => { return value != j })
                break
            }
        }
        if (!authFound) {
            incorrectAuthIndex.push(i)
        }
    }

    return [incorrectAuthIndex, missingAuthIndex]
}

/**
 * Compares two author names part by part, splitting on single spaces.
 * A single-letter part is treated as an initial and matches any part
 * starting with that letter. This applies to every part, including the
 * last name.
 *
 * Periods are removed before comparing. Comparison is case-sensitive.
 * Names with leading, trailing or repeated spaces never match.
 *
 * @param {string} name1 - The first author name, e.g. "J. D. Walkins".
 * @param {string} name2 - The second author name, e.g. "Jarren Des Walkins".
 * @returns {boolean} True if both names have the same number of parts and
 *     every pair matches exactly or by initial, otherwise false.
*/
function compare2Authors(name1, name2) {
    name1 = name1.replaceAll(".", "")
    name2 = name2.replaceAll(".", "")
    name1 = name1.split(" ")
    name2 = name2.split(" ")

    // Initial checks
    if (name1.length != name2.length) {
        return false
    }

    if (name1.includes("") || name2.includes("")) {
        return false
    }

    for (let i = 0; i < name1.length; i++) {
        let match = false
        if ((name1[i].length == 1 || name2[i].length == 1) && name1[i][0] == name2[i][0]) {
            match = true
        } else if (name1[i] == name2[i]) {
            match = true
        }


        if (!match) {
            return false
        }
    }

    return true
}

// API function call for saving the reference list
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

/**
 * Trims leading and trailing whitespace from the metadata of each reference.
 * All string fields in `metaData`, and all items in its array fields, are
 * trimmed, regardless of the field names.
 *
 * Note: the references are modified in place.
 *
 * @param {Array<Object>} references - An array of reference objects, each with
 *     a `metaData` object. Arrays in `metaData` must contain only strings.
 * @returns {Array<Object>} The same array that was passed in, now trimmed.
*/
function trimReferences(references) {
    for (let i = 0; i < references.length; i++) {
        for (const [key, value] of Object.entries(references[i].metaData)) {
            if (typeof value === 'string') {
                references[i].metaData[key] = value.trim()
            }

            else if (Array.isArray(value)) {
                for (let j = 0; j < value.length; j++) {
                    value[j] = value[j].trim()
                }
            }
        }
    }
    return references
}

/**
 * Prepares the reference list and saves it to the backend.
 *
 * Note: the references passed in are modified in place.
 *
 * @param {string} filename - Name of the file, passed to `saveReferenceList`.
 * @param {Array<Object>} references - An array of reference objects, each with
 *     a `metaData` object.
 * @param {number} amountRefValidated - Integer count of validated references,
 *     passed to `saveReferenceList`.
*/
function saveReferences(filename, references, amountRefValidated) {
    references = trimReferences(references)
    updateRefList(filename, references, amountRefValidated)
}

function localStorageTrack(storage_id, refId, field){
    let activeFields = JSON.parse(localStorage.getItem(storage_id));
    if (!activeFields.hasOwnProperty(refId)) {
        activeFields[refId] = {};
    }
    activeFields[refId][field] = true;
    localStorage.setItem(storage_id, JSON.stringify(activeFields));
}

function getActiveKey(item) {
    let activeItem = !!item.genMetaData ? item.genMetaData : item.metaData;
    const keys = Object.keys(activeItem);
    let filteredMeta = {};
    let active = JSON.parse(localStorage.getItem("activeIds"));
    let hasActive = active.hasOwnProperty(item.id);

    function metaDataAddModified(key) {
        filteredMeta[key] = item.metaData[key];
        localStorageTrack("manual-input", item.id, key)
    }

    keys.forEach(key => {
        const manualValue = item.metaData[key]
        const userEdited = hasActive && active[item.id].hasOwnProperty(key)
        const hasManualValue = manualValue != null && manualValue.length !== 0

        if (userEdited) {
            filteredMeta[key] = manualValue
        }

        else if(typeof item.metaData[key] == 'string'){
            if(item.metaData[key] !== ""){
                metaDataAddModified(key);
            }
            else{
                filteredMeta[key] = item.genMetaData[key];
            }
        }
        else if(Array.isArray(item.metaData[key])){
            if(item.metaData[key].length == 0)
                filteredMeta[key] = item.genMetaData[key];
            else
                filteredMeta[key] = manualValue;
        }

        else if(item.metaData[key] != null){
            metaDataAddModified(key);
        }
        else {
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

// Read-only author list with mismatches highlighted (Created by AI, adjusted by man)
function AuthorsText({ authors, correctAuthors, correctAuthorsBool }) {
    const extracted = (authors ?? []).map((author) => author.trim()).filter(Boolean)
    const lookup = correctAuthors ?? []

    // Only compare when the authors are marked as incorrect
    if (correctAuthorsBool !== false || lookup.length === 0) {
        return <span>{extracted.join(", ") || "-"}</span>
    }

    const [incorrect, missing] = mismatchedAuthors(extracted, lookup)

    return (
        <span>
            {extracted.length === 0 && "-"}
            {extracted.map((author, i) => (
                <span key={i}>
                    {i > 0 && ", "}
                    <span className={incorrect.includes(i) ? "author-mismatch" : undefined}>
                        {author}
                    </span>
                </span>
            ))}
            {missing.length > 0 && (
                <span className="author-missing">
                    {" "}(missing: {missing.map((i) => lookup[i]).join(", ")})
                </span>
            )}
        </span>
    )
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
                    let data = EMPTY_META;
                    data["correctAuthorsBool"] = null;
                    data["correctYearBool"] = null;
                    data["correctStatus"] = null;
                    onReset(id, data);
                    let active = JSON.parse(localStorage.getItem("activeIds"));
                    delete manualInput[id];
                    delete active[id];
                    localStorage.setItem("activeIds", JSON.stringify(active));
                    localStorage.setItem("manual-input", JSON.stringify({}));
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
            let bools = ["correctAuthorsBool", "correctYearBool", "correctStatus"];
            let metaData = item["metaData"];
            let genMetaData = item["genMetaData"];
            let active = JSON.parse(localStorage.getItem("activeIds"));
            for(let i = 0; i < bools.length; i++){
                if(bool != genMetaData[bools[i]] && metaData[bools[i]] != bool){
                    metaData[bools[i]] = bool;
                }
                if(bool == genMetaData[bools[i]]){
                    metaData[bools[i]] = null;
                    if(!!active[id] && Object.hasOwn(active[id], bools[i]))
                        delete active[id][bools[i]];
                    if(!!manualInput[id] && Object.hasOwn(manualInput[id], bools[i])){
                        delete manualInput[id][bools[i]];
                    }
                }      
            }
            localStorage.setItem("manual-input", JSON.stringify(manualInput));
            localStorage.setItem("activeIds", JSON.stringify(manualInput));
            onReset(id, metaData);
        }
    }

    return (
        <div className="reference-output-container">
            <div className="reference-output-name-container">
                <p className="reference-line">
                    {referenceManualInputExists && manualInput[item.id]["name"] ? (<span className="reference-modified"><img src={manual_img} className="icon-box"></img></span>) : null}
                    <strong style={{ color: getStatusTitleColor(meta.correctStatus, meta.correctAuthorsBool, meta.correctYearBool) }}>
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
                    {referenceManualInputExists && manualInput[item.id]["correctStatus"] ? (<span className="reference-modified"><img src={manual_img} className="icon-box"></img></span>) : null}
                    <strong className="reference-label" style={{ color: flagColor(Boolean(meta?.correctStatus))}}>Source</strong>
                    <span>:</span>
                    <EditableText
                        value={meta.source}
                        editMode={editMode}
                        placeholder="Source"
                        onChange={(v) => onFieldChange(item.id, "source", v)}
                        isHyperlink={true}
                    />
                    {editMode && (
                        <CorrectToggle
                            value={meta.correctStatus}
                            onChange={(v) => onFieldChange(item.id, "correctStatus", v)}
                        />
                    )}
                    
                </p>
                <p className="reference-line">
                    {referenceManualInputExists && (manualInput[item.id]["correctAuthorsBool"] || manualInput[item.id]["authors"]) ? (<span className="reference-modified"><img src={manual_img} className="icon-box"></img></span>) : null}
                    <strong className="reference-label" style={{ color: flagColor(meta.correctAuthorsBool) }}>Author</strong>
                    <span>:</span>
                    {editMode ? (
                        <EditableText
                            value={Array.isArray(meta.authors) ? meta.authors.join(";") : meta.authors}
                            editMode={editMode}
                            placeholder="Authors (separate with ;)"
                            onChange={(v) => onFieldChange(item.id, "authors", v.split(";"))}
                        />
                    ) : (
                        <AuthorsText
                            authors={meta.authors}
                            correctAuthors={meta.correctAuthors}
                            correctAuthorsBool={meta.correctAuthorsBool}
                        />
                    )}
                    {editMode && (
                        <CorrectToggle
                            value={meta.correctAuthorsBool}
                            onChange={(v) => onFieldChange(item.id, "correctAuthorsBool", v)}
                        />
                    )}
                </p>
                <p className="reference-line">
                    {referenceManualInputExists && (manualInput[item.id]["year"] || manualInput[item.id]["correctYearBool"]) ? (<span className="reference-modified"><img src={manual_img} className="icon-box"></img></span>) : null}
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
                    {referenceManualInputExists && manualInput[item.id]["venue"] ? (<span className="reference-modified"><img src={manual_img} className="icon-box"></img></span>) : null}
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
                    {referenceManualInputExists && manualInput[item.id]["rawText"] ? (<span className="reference-modified"><img src={manual_img} className="icon-box"></img></span>) : null}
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
                <div className="bottom-reference-buttons">
                    <div className="fast-correct">
                        <div className="fast-correct-container">
                            <button className={"correct-toggle"} onClick={() => fastCorrectToggle(item.id, true)} id="accept"><span >✓ Accept</span></button>
                            <button className={"correct-toggle"} onClick={() => fastCorrectToggle(item.id, false)} id="reject"><span  onClick={() => fastCorrectToggle(item.id, false)}>✗ Reject</span></button>
                        </div>
                    </div>
                    {editMode &&  
                    <button className="reset-button" onClick={() => resetReference(item.id)}><img src={reset_img}></img><span className="reset-button-text">Reset</span></button>}
                </div>

            </div>
        </div>
    )
}


// Counted locally so it updates while editing
function countValidated(localStorageValue){
    const validated = localStorageValue.filter((item) => {
        const m = getActiveKey(item);
        return m.correctAuthorsBool && m.correctYearBool && m.correctStatus;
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
                return { ...item, "metaData": { ...item["metaData"], [field]: value } };
            })
        );
        localStorage.setItem("saved", false);
        localStorageTrack("activeIds", refId, field);
    }


    function resetReferenceLocalStorage(refId, value) {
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

    return (
        <div className="references-blur-container">
            <div className="references-container references-container-bg">
                <div className="references-titlebar-container" />
            </div>
            <div className="references-container">
                <div className="references-titlebar-container">
                    <div className="references-title-container">
                        <p>{filename}</p>
                    </div>
                    <div className="right-corner-container">
                        <p>{validated}/{localStorageValue.length}</p>
                        <button className="references-close-button" onClick={() => {
                            if (localStorage.getItem("saved") == 'true')
                                exit_func();
                            else if (confirm("Unsaved changes, proceed?")) {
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
                            onReset={resetReferenceLocalStorage}
                        />
                    ))}
                </div>

                <Legend />
                <div className="references-button-container">
                    <div className="references-button" title="Save" onClick={() => saveReferences(filename, localStorageValue, validated)}>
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

