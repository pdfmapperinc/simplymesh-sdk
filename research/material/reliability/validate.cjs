const fs = require("node:fs");
const path = require("node:path");
const validator = require(process.env.ASSETOPT_GLTF_VALIDATOR || path.resolve(".deps/glb-validator/node_modules/gltf-validator"));
validator.validateBytes(new Uint8Array(fs.readFileSync(process.argv[2]))).then(r => {
    console.log(JSON.stringify({version:r.validatorVersion,errors:r.issues.numErrors,warnings:r.issues.numWarnings,messages:r.issues.messages}));
}).catch(e => {console.error(e); process.exitCode=1;});
