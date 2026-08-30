// Stub standing in for waveform-generator/render-waveform.js -- same CLI
// contract, writes a dummy webm-named file (not a real video, just for
// testing that the orchestrator wires paths/flags correctly).
const fs = require('fs');
const args = process.argv.slice(2);
const withAudio = args.includes('--with-audio');
const positional = args.filter((a) => !a.startsWith('--'));
const [inputPath, outputPath] = positional;
console.log(`Fake render: ${inputPath} -> ${outputPath} (withAudio=${withAudio})`);
fs.writeFileSync(outputPath, 'fake webm content');
console.log(`Done — wrote ${outputPath}`);
