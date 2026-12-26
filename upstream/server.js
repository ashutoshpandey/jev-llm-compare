const http = require('http');
let slow = false;

http.createServer((req, res) => {
    if (req.url === '/fault/slow')  { slow = true;  return res.end('upstream is now slow'); }
    if (req.url === '/fault/reset') { slow = false; return res.end('upstream is normal'); }

    const delay = slow ? 10000 : 50;   // 10 seconds when "slow"
    setTimeout(() => res.end('{"data":"ok"}'), delay);
}).listen(4000, () => console.log('Upstream running on port 4000'));
