const fs = require('fs');
const { Pool } = require('pg');
const express = require('express');
const client = require('prom-client');

const app = express();
const UPSTREAM_URL = process.env.UPSTREAM_URL || 'http://localhost:4000/data';

// Prometheus metrics
const register = new client.Registry();
client.collectDefaultMetrics({ register });

const activeDbConnections = new client.Gauge({
    name: 'db_pool_connections_active',
    help: 'Number of active database connections held by the application',
    registers: [register]
});

// Counts every request, split by route and status (200, 500...)
const httpRequests = new client.Counter({
    name: 'http_requests_total',
    help: 'Total HTTP requests',
    labelNames: ['route', 'status'],
    registers: [register]
});

const pool = new Pool({
    connectionString: process.env.DATABASE_URL || 'postgresql://postgres:postgres@localhost:5432/postgres',
    max: 10,
    connectionTimeoutMillis: 2000
});
pool.on('error', (err) => {
    console.error(`[${new Date().toISOString()}] Database client error: ${err.stack}`);
});

let memoryLeakArray = [];

// Endpoint to expose Prometheus metrics
app.get('/metrics', async (req, res) => {
    res.set('Content-Type', register.contentType);
    res.end(await register.metrics());
});

// Normal work endpoint (DB query + disk write + upstream call)
app.get('/work', async (req, res) => {
    try {
        await pool.query('SELECT 1');
        fs.appendFileSync('/data/work.log', `${new Date().toISOString()} work done\n`);
        const result = await fetch(UPSTREAM_URL, { signal: AbortSignal.timeout(3000) });
        if (!result.ok) throw new Error(`Upstream returned status ${result.status}`);

        httpRequests.inc({ route: '/work', status: '200' });
        res.send('ok');
    } catch (err) {
        console.error(`[${new Date().toISOString()}] /work failed: ${err.stack}`);
        httpRequests.inc({ route: '/work', status: '500' });
        res.status(500).send('error');
    }
});

// Fault 1: Memory OOM
app.get('/fault/oom', (req, res) => {
    setInterval(() => {
        memoryLeakArray.push(new Array(1024 * 1024).fill('memory_leak_chunk'));
    }, 50);
    res.send("Memory OOM fault initiated.");
});

// Fault 2: DB pool exhaustion (connections taken, never returned)
app.get('/fault/db-pool', (req, res) => {
    for (let i = 0; i < 20; i++) {
        pool.connect().then(() => {
            activeDbConnections.inc();
        }).catch(err => {
            console.error("Connection failed:", err.message);
        });
    }
    res.send("DB Pool exhaustion initiated.");
});

// Fault 3: Disk full (fills the 20 MB /data volume)
app.get('/fault/disk', (req, res) => {
    try {
        for (let i = 0; ; i++) {
            fs.writeFileSync(`/data/fill-${i}.bin`, Buffer.alloc(1024 * 1024));
        }
    } catch (e) {
        // disk is full now
    }
    res.send("Disk fault initiated.");
});

app.listen(3000, () => {
    console.log('Node.js Emitter running on port 3000');
});