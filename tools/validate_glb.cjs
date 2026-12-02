const fs = require("node:fs");
const path = require("node:path");
const folder = path.resolve(process.argv[2]);
const validator = require(path.join(folder, "node_modules", "gltf-validator"));

async function main(files) {
    if (!files.length) throw new Error("Specify GLB paths");
    for (const file of files) {
        const result = await validator.validateBytes(new Uint8Array(fs.readFileSync(file)), { uri: file });
        const {numErrors, numWarnings, numInfos, numHints, messages} = result.issues;
        console.log(JSON.stringify({file, numErrors, numWarnings, numInfos, numHints, messages}));
        if (numErrors) process.exitCode = 1;
    }
}

main(process.argv.slice(3)).catch((error) => {
    console.error(error);
    process.exitCode = 1;
});
