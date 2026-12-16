import "./referencesOutput.css"
import { useState, useEffect } from "react"
import x_img from "../assets/x.svg"
import plus_img from "../assets/plus.svg"
import pen_img from "../assets/pen.svg"
import save_img from "../assets/save-icon.svg"
import GeneratedValues, {
    GeneratedHint,
    AuthorsText,
    YearText,
    getAuthorLabelColor
} from "./generatedValues.jsx"
import Legend from "./legend.jsx"
import manual_img from "../assets/Manual.svg"
import { checkResults, saveReferenceList } from "../utils/APICalls.js"
import { EMPTY_META, COLORS } from "../utils/constants.js"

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

function trimReferences(references) {
    for (let i = 0; i < references.length; i++) {
        for (const [key, value] of Object.entries(references[i].metaData)) {
            if (typeof value === "string") {
                references[i].metaData[key] = value.trim();
            } else if (Array.isArray(value)) {
                for (let j = 0; j < value.length; j++) {
                    value[j] = value[j].trim();
                }
            }
        }
    }
    return references;
}

// Takes the file name and the list directly instead of reading them from localStorage
async function updateRefList(filename, references, amountRefValidated) {
    try {
        const trimmedReferences = trimReferences(references);
        await saveReferenceList(filename, trimmedReferences, amountRefValidated);

        // only runs if the save succeeded
        localStorage.setItem("saved", "true");
        localStorage.setItem("activeIds", JSON.stringify({}));
        localStorage.setItem("manual-input", JSON.stringify({}));
    } catch (err) {
        console.error("Save failed:", err);
        alert("Could not save the reference list");
    }
}

function localStorageTrack(storage_id, refId, field) {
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
        const manualVal = item.metaData[key];
        if (hasActive && active[item.id].hasOwnProperty(key)) {
            filteredMeta[key] = manualVal;
        }
        else if (typeof manualVal === "string") {
            if (manualVal !== "") {
                metaDataAddModified(key);
            }
            else {
                filteredMeta[key] = item.genMetaData[key];
            }
        }
        else if (Array.isArray(manualVal)) {
            if (manualVal.length > 0) {
                metaDataAddModified(key);
            }
            else {
                filteredMeta[key] = item.genMetaData[key];
            }
        }
        else if (manualVal != null) {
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
function EditableText({ value, editMode, placeholder, onChange, isHyperlink = false }) {
    const displayValue = Array.isArray(value) ? value.join(", ") : value;
    if (!editMode && isHyperlink && displayValue) {
        return <span><a href={displayValue} target="_blank">{displayValue || "-"}</a></span>;
    }
    if (!editMode) return <span>{displayValue || "-"}</span>;
    return (
        <>
            <input
                className="reference-input"
                value={displayValue ?? ""}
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

// Reference jsx object inside the references window
function ReferenceItem({ item, editMode, onFieldChange }) {
    const meta = getActiveKey(item);
    let manualInput = JSON.parse(localStorage.getItem("manual-input"));
    let referenceManualInputExists = manualInput.hasOwnProperty(item.id);

    const lookupAuthors =
        meta.correctAuthors && meta.correctAuthors.length > 0
            ? meta.correctAuthors
            : item.genMetaData?.correctAuthors;
    const lookupYear = meta.correctYear || item.genMetaData?.correctYear;

    return (
        <div className="reference-output-container">
            <div className="reference-output-name-container">
                <p className="reference-line">
                    {referenceManualInputExists && manualInput[item.id]["name"] ? (<span className="reference-modified"><img src={manual_img} className="icon-box"></img></span>) : null}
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
                <GeneratedHint item={item} fields={["name"]} />
            </div>
            <div className="reference-output-metadata-container">
                <p className="reference-line">
                    {referenceManualInputExists && manualInput[item.id]["source"] ? (<span className="reference-modified"><img src={manual_img} className="icon-box"></img></span>) : null}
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
                <GeneratedHint item={item} fields={["source"]} />
                <p className="reference-line">
                    {referenceManualInputExists && (manualInput[item.id]["correctAuthorsBool"] || manualInput[item.id]["authors"]) ? (<span className="reference-modified"><img src={manual_img} className="icon-box"></img></span>) : null}
                    <strong
                        className="reference-label"
                        style={{ color: getAuthorLabelColor(meta.authors, lookupAuthors, meta.correctAuthorsBool) }}
                    >
                        Author
                    </strong>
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
                <GeneratedHint item={item} fields={["authors", "correctAuthors"]} />
                <p className="reference-line">
                    {referenceManualInputExists && (manualInput[item.id]["year"] || manualInput[item.id]["correctYearBool"]) ? (<span className="reference-modified"><img src={manual_img} className="icon-box"></img></span>) : null}
                    <strong className="reference-label" style={{ color: flagColor(meta.correctYearBool) }}>Year</strong>
                    <span>:</span>
                    {editMode ? (
                        <EditableText
                            value={meta.year}
                            editMode={editMode}
                            placeholder="Year"
                            onChange={(v) => onFieldChange(item.id, "year", v)}
                        />
                    ) : (
                        <YearText
                            year={meta.year}
                            correctYear={lookupYear}
                            correctYearBool={meta.correctYearBool}
                        />
                    )}
                    {editMode && (
                        <CorrectToggle
                            value={meta.correctYearBool}
                            onChange={(v) => onFieldChange(item.id, "correctYearBool", v)}
                        />
                    )}
                </p>
                <GeneratedHint item={item} fields={["year", "correctYear"]} />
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
            </div>
        </div>
    )
}

export const UseLocalStorage = (key, initialValue) => {
    const [value, setValue] = useState(() => {
        const storedValue = localStorage.getItem(key);
        if (storedValue) {
            return JSON.parse(storedValue)
        }
        return initialValue;
    });
    useEffect(() => {
        localStorage.setItem(key, JSON.stringify(value));
    }, [key, value]);

    return [value, setValue];
};

function ReferencesOutput({ filename = "No_name.pdf", exit_func }) {
    const [localStorageValue, setLocalStorageValue] = UseLocalStorage("content", []);
    const [editMode, setEditMode] = useState(false);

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

    useEffect(() => {
        let cancelled = false;
        setLocalStorageValue([]);
        localStorage.setItem("saved", true);
        localStorage.setItem("activeIds", JSON.stringify({}));
        localStorage.setItem("manual-input", JSON.stringify({}));
        checkResults([filename]).then((result) => {
            if (!cancelled && result?.length > 0) {
                setLocalStorageValue(result[0].references);
            }
        });
        return () => { cancelled = true; };
    }, [filename]);

    const validated = localStorageValue.filter((item) => {
        const m = getActiveKey(item);
        return m.correctAuthorsBool && m.correctYearBool;
    }).length;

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