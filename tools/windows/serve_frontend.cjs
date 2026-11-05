// MAIN only serves already-built files. Expo/Metro is not loaded in this process.
const path = require('node:path');
const [previewModule, root, rawPort] = process.argv.slice(2);
const port = Number(rawPort);
if (!previewModule || !root || !Number.isInteger(port) || port < 1 || port > 65535) {
  throw new Error('Expected preview module, exported directory and local port');
}
const server = require(path.resolve(previewModule)).createPreviewServer({ root: path.resolve(root) });
server.prependListener('request', (_request, response) => response.setHeader('X-AllDay-Frontend', 'static'));
server.listen(port, '127.0.0.1', () => console.log(`MAIN static frontend: http://127.0.0.1:${port}`));
