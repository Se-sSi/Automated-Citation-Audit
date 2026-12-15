// GLobal API variables
const PORT = "8000"
const IP_ADDRESS = "127.0.0.1"
const SIG = "/api"

/**
 * Uploads files to the backend.
 *
 * Only accepts FormData. A FileList or an array of files
 * will not be sent correctly. Append each file under
 * the "files" key before calling this function.
 * Access the Array holding the filenames as data["filename"][0]
 *
 * @param {FormData} formData - The files to upload
 * @returns {Promise<Object<string, Array<Array<string>>} The filenames that were successfully uploaded
*/
export async function uploadFiles(files) {
    const baseUrl = `http://${IP_ADDRESS}:${PORT}${SIG}/upload`
    const response = await fetch(baseUrl, {
        method: 'POST',
        body: files
    });

    if (!response.ok) throw new Error(`HTTP error: ${response.status}`)

    let data = await response.json();
    return data;
}

/**
 * Gets the results for multiple PDFs.
 *
 * Takes an array of filenames and sends each one as a
 * "filenames" query parameter in a GET request to the
 * check-results endpoint. Throws an Error if the
 * response status is not in the 200-299 range.
 *
 * @param {string[]} filenames - The names of the PDF files to check
 * @returns {Promise<Array<Object<string, any>>>} An array of result objects
*/
export async function checkResults(filenames) {
    const baseUrl = `http://${IP_ADDRESS}:${PORT}${SIG}/check-results`
    const params = new URLSearchParams();
    filenames.forEach((name) => params.append("filenames", name));

    const response = await fetch(`${baseUrl}?${params}`, {
        method: 'GET'
    });

    if (!response.ok) throw new Error(`HTTP error: ${response.status}`)

    let data = await response.json();
    return data;
}

/**
 * Checks the status from the backend.
 *
 * Sends a GET request to the check-status endpoint.
 * Throws an Error if the response status is not in the
 * 200-299 range. Network failures and invalid JSON
 * also cause errors, so handle them where this is called.
 *
 * @returns {Promise<Array<Object<string, any>>>} A list of status objects
*/
export async function checkStatus() {
    const baseUrl = `http://${IP_ADDRESS}:${PORT}${SIG}/check-status`

    const response = await fetch(baseUrl, {
        method: 'GET'
    });

    if (!response.ok) throw new Error(`HTTP error: ${response.status}`)

    let data = await response.json();
    return data;
}

/**
 * Saves the updated reference list for a PDF.
 *
 * Sends the filename, the reference list (as JSON text)
 * and amountRefValidated as form data in a POST request
 * to the save-reference-list endpoint. Throws an Error if
 * the response status is not in the 200-299 range.
 *
 * @param {string} filename - The name of the PDF file
 * @param {Array<Object<string, any>>} references - The updated reference list
 * @param {number} amountRefValidated - The validated reference amount
 * @returns {Promise<void>} Resolves when the request succeeds
*/
export async function saveReferenceList(filename, references, amountRefValidated) {
    const baseUrl = `http://${IP_ADDRESS}:${PORT}${SIG}/save-reference-list`;

    const formData = new FormData();
    formData.append("pdf", filename);
    formData.append("reference_list", JSON.stringify(references));
    formData.append("amountRefValidated", amountRefValidated);

    const response = await fetch(baseUrl, {
        method: "POST",
        body: formData
    });

    if (!response.ok) throw new Error(`HTTP error: ${response.status}`);
}


/**
 * Resets one entry to so it default to using genMetaData 
 *
 * @param {string} filename - The name of the PDF file
 * @param {Array<Object<string, any>>} references - The updated reference list
 * @param {number} amountRefValidated - The validated reference amount
 * @param {number} index - The entry to reset.
 * @returns {Promise<void>} Resolves when the request succeeds
*/
export async function resetReference(filename, references, amountRefValidated, index) {
    references[index] = 
    await saveReferenceList(filename, references, amountRefValidated);
}



