import "./generatedValues.css"
import { COLORS } from "../utils/constants.js"
import { mismatchedAuthors } from "../utils/sharedLogic.js"

const TOOL_ROWS = [
    { label: "Name", field: "name" },
    { label: "Author", field: "authors", flag: "correctAuthorsBool" },
    { label: "Year", field: "year", flag: "correctYearBool" },
    { label: "Raw text", field: "rawText" },
    { label: "Source", field: "source"},
]

const LOOKUP_ROWS = [
    { label: "Name", field: "lookupName" },
    { label: "Correct Authors", field: "correctAuthors", showWhenFalse: "correctAuthorsBool" },
    { label: "Correct Year", field: "correctYear", showWhenFalse: "correctYearBool" },
    { label: "Database", field: "lookupDatabase" },
    { label: "Method", field: "lookupMethod" },
    { label: "Searched", field: "lookupSearch" },
    { label: "Confidence", field: "lookupConfidence" },
    { label: "Reference Type", field: "lookupType" },
    { label: "Venue", field: "lookupVenue" },
    { label: "Source", field: "lookupSource"},
]

const ROWS = [...TOOL_ROWS, ...LOOKUP_ROWS]

const FLAG_SYMBOL = { true: "✓", false: "✕" }
const FLAG_TEXT = { true: "Tool: correct", false: "Tool: incorrect" }

function toAuthorArray(authors) {
    if (!authors) return []
    const list = Array.isArray(authors) ? authors : String(authors).split(";")
    return list.map((a) => String(a).trim()).filter(Boolean)
}

function normalize(value) {
    if (value === null || value === undefined) return ""
    if (Array.isArray(value)) {
        return value.map((v) => String(v).trim()).filter(Boolean).join(", ")
    }
    return String(value).trim()
}

function getAuthorLabelColor(authors, correctAuthors, correctAuthorsBool) {
    if (correctAuthorsBool === true) return COLORS.ok
    if (correctAuthorsBool !== false) return undefined

    const extracted = toAuthorArray(authors)
    const lookup = toAuthorArray(correctAuthors)

    if (extracted.length === 0 || lookup.length === 0) {
        return COLORS.bad
    }

    const [incorrect] = mismatchedAuthors(extracted, lookup)
    if (incorrect.length < extracted.length) {
        return COLORS.warning
    }

    return COLORS.bad
}

function AuthorsText({ authors, correctAuthors, correctAuthorsBool, showMissing = true }) {
    const extracted = toAuthorArray(authors)
    const lookup = toAuthorArray(correctAuthors)

    if (correctAuthorsBool !== false) {
        return <span>{extracted.join(", ") || "-"}</span>
    }

    if (lookup.length === 0) {
        return (
            <span>
                {extracted.length === 0 && "-"}
                {extracted.map((author, i) => (
                    <span key={i}>
                        {i > 0 && ", "}
                        <span className="author-mismatch">{author}</span>
                    </span>
                ))}
            </span>
        )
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
            {showMissing && missing.length > 0 && (
                <span className="author-missing">
                    {" "}(missing: {missing.map((i) => lookup[i]).join(", ")})
                </span>
            )}
        </span>
    )
}

function YearText({ year, correctYear, correctYearBool, showCorrect = true }) {
    const extracted = normalize(year)
    const lookup = normalize(correctYear)

    if (correctYearBool !== false) {
        return <span>{extracted || "-"}</span>
    }

    return (
        <span>
            {extracted || "-"}
            {showCorrect && lookup !== "" && lookup !== extracted && (
                <span className="value-missing">
                    {" "}(correct: {lookup})
                </span>
            )}
        </span>
    )
}

function nothingGenerated(generated) {
    return ROWS.every((row) => normalize(generated[row.field]) === "")
}

function renderFlag(flag) {
    if (!FLAG_SYMBOL[flag]) return null
    return (
        <span
            className={`reference-generated-flag reference-generated-flag-${flag ? "yes" : "no"}`}
            title={FLAG_TEXT[flag]}
        >
            {FLAG_SYMBOL[flag]}
        </span>
    )
}

function GeneratedValues({ manual, generated }) {
    if (!manual || !generated) return null

    if (nothingGenerated(generated)) {
        return (
            <div className="reference-generated-container">
                <p className="reference-generated-title">Nothing was extracted</p>
            </div>
        )
    }

    return (
        <div className="reference-generated-container reference-generated-columns">
            <div className="reference-generated-column reference-lookup-column">
                <p className="reference-generated-title">Lookup information</p>
                    {LOOKUP_ROWS.map((row, index) => {
                        return (
                            <div key={row.field}>
                                <p className="reference-generated-line">
                                    <strong>{row.label}:</strong>{" "}
                                    {row.field == "lookupSource" && /^https?:\/\//i.test(generated[row.field]) ? (
                                        <a href={generated[row.field]} target="_blank" rel="noopener noreferrer">
                                            {normalize(generated[row.field])}
                                        </a>
                                    ) : (
                                        normalize(generated[row.field]) || "-"
                                    )}
                                </p>
                                {(index < LOOKUP_ROWS.length - 1) && <hr className="reference-break-line"/>}
                            </div>
                        )
                    })}
            </div>

            <div className="reference-generated-column reference-tool-column">
                <p className="reference-generated-title">Extracted information</p>
                {TOOL_ROWS.map((row, index) => {
                    const flag = row.flag ? generated[row.flag] : null
                    const labelColor =
                        row.field === "authors"
                            ? getAuthorLabelColor(generated.authors, generated.correctAuthors, generated.correctAuthorsBool)
                            : row.field === "year"
                                ? (generated.correctYearBool === true ? COLORS.ok : generated.correctYearBool === false ? COLORS.bad : undefined)
                                : undefined

                    return (
                        <div key={index}>
                        <p className="reference-generated-line">
                            <strong style={labelColor ? { color: labelColor } : undefined}>{row.label}:</strong>{" "}
                            {row.field === "authors" ? (
                                <AuthorsText
                                    authors={generated.authors}
                                    correctAuthors={generated.correctAuthors}
                                    correctAuthorsBool={generated.correctAuthorsBool}
                                    showMissing={false}
                                />
                            ) : row.field === "year" ? (
                                <YearText
                                    year={generated.year}
                                    correctYear={generated.correctYear}
                                    correctYearBool={generated.correctYearBool}
                                    showCorrect={false}
                                />
                            ) : row.field == "source" && /^https?:\/\//i.test(generated[row.field]) ? (
                                <a href={generated[row.field]} target="_blank" rel="noopener noreferrer">
                                    {normalize(generated[row.field])}
                                </a>
                            ) : (
                                normalize(generated[row.field]) || "-"
                            )}
                            {renderFlag(flag)}
                        </p>
                        {(index < TOOL_ROWS.length - 1) && <hr className="reference-break-line"/>}
                        </div> 
                    )
                })}
            </div>
        </div>
    )
}

export default GeneratedValues