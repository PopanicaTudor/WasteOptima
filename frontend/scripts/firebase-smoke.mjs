import { readFile } from 'node:fs/promises';
import { createInterface } from 'node:readline/promises';
import { Writable } from 'node:stream';
import { deleteApp, getApps, initializeApp } from 'firebase/app';
import { initializeAuth, inMemoryPersistence, onAuthStateChanged, signInWithEmailAndPassword, signOut } from 'firebase/auth';
import { get, getDatabase, goOffline, onValue, ref } from 'firebase/database';

const TIMEOUT_MS = 15_000;

async function withTimeout(promise) {
  let timer;
  try {
    return await Promise.race([
      promise,
      new Promise((_, reject) => {
        timer = setTimeout(() => reject(new Error('Firebase test timed out')), TIMEOUT_MS);
      }),
    ]);
  } finally {
    clearTimeout(timer);
  }
}

async function loadOptions() {
  const file = new URL('../src/environments/firebase.local.json', import.meta.url);
  const options = JSON.parse(await readFile(file, 'utf8'));
  const fields = ['apiKey', 'authDomain', 'databaseURL', 'projectId', 'appId'];
  const filled = fields.every((field) => typeof options?.[field] === 'string' &&
    options[field].trim() && !options[field].trim().startsWith('REPLACE_WITH_'));
  const database = filled && new URL(options.databaseURL);
  if (!database || database.protocol !== 'https:' ||
      !/\.(firebaseio\.com|firebasedatabase\.app)$/.test(database.hostname)) {
    throw new Error('Invalid local Firebase configuration');
  }
  return options;
}

async function verifyConnectivity(app, auth) {
  const unsubscribes = [];
  let database;
  try {
    const user = await withTimeout(new Promise((resolve) => {
      unsubscribes.push(onAuthStateChanged(auth, resolve));
    }));
    if (user !== null) {
      throw new Error('Expected unauthenticated state');
    }
    console.log('PASS · Firebase Auth raportează starea inițială neautentificată.');

    database = getDatabase(app);
    await withTimeout(new Promise((resolve, reject) => {
      unsubscribes.push(onValue(ref(database, '.info/connected'), (snapshot) => {
        if (snapshot.val() === true) {
          resolve();
        }
      }, reject));
    }));
    console.log('PASS · Firebase RTDB .info/connected a raportat true.');

    try {
      await withTimeout(get(ref(database, 'operational')));
    } catch (error) {
      const code = error?.code ?? error?.message ?? '';
      if (/^(?:database\/)?permission[-_ ]denied\.?$/i.test(code)) {
        console.log('PASS · Citirea neautentificată a fost respinsă (permission-denied).');
        return;
      }
      throw error;
    }
    throw new Error('Protected data was readable');
  } finally {
    for (const unsubscribe of unsubscribes) {
      unsubscribe();
    }
    if (database) {
      goOffline(database);
    }
  }
}

async function verifyPasswordSignIn(auth) {
  if (!process.stdin.isTTY) {
    throw new Error('Interactive terminal required');
  }
  const output = new Writable({ write(_chunk, _encoding, done) { done(); } });
  const input = createInterface({ input: process.stdin, output, terminal: true, historySize: 0 });
  const cancelled = new AbortController();
  input.on('SIGINT', () => cancelled.abort());
  const signal = AbortSignal.any([AbortSignal.timeout(120_000), cancelled.signal]);
  let email;
  let password;
  try {
    process.stdout.write('E-mailul contului temporar (ascuns): ');
    email = await input.question('', { signal });
    process.stdout.write('\nParola contului temporar (ascunsă): ');
    password = await input.question('', { signal });
  } finally {
    input.close();
    process.stdout.write('\n');
  }

  if (!email.trim() || !password) {
    throw new Error('Temporary account credentials are required');
  }
  const credential = await withTimeout(signInWithEmailAndPassword(auth, email.trim(), password));
  if (!credential.user || auth.currentUser !== credential.user) {
    throw new Error('Firebase sign-in did not establish a session');
  }
  await withTimeout(signOut(auth));
  console.log('PASS · Autentificarea cu e-mail și parolă și închiderea sesiunii au reușit.');
}

async function main() {
  const mode = process.argv.slice(2);
  if (mode.length > 1 || (mode.length === 1 && mode[0] !== '--email-password')) {
    console.error('Utilizare: npm run smoke:firebase -- [--email-password]');
    return 1;
  }
  let step = 'configurația locală Firebase';
  let app;
  try {
    const options = await loadOptions();
    step = 'inițializarea Firebase';
    app = initializeApp(options, 'wasteoptima-smoke');
    const auth = initializeAuth(app, { persistence: inMemoryPersistence });
    console.log('PASS · Firebase App și Firebase Auth au fost inițializate.');
    if (mode.length) {
      step = 'autentificarea cu contul temporar';
      await verifyPasswordSignIn(auth);
    } else {
      step = 'starea de autentificare, conexiunea sau regulile RTDB';
      await verifyConnectivity(app, auth);
    }
    return 0;
  } catch {
    console.error(`FAIL · Verificarea a eșuat la ${step}.`);
    return 1;
  } finally {
    if (app) {
      await withTimeout(deleteApp(app));
      if (getApps().length !== 0) {
        throw new Error('Firebase app was not cleaned up');
      }
      console.log('PASS · Testul a eliberat instanța Firebase.');
    }
  }
}

try {
  process.exitCode = await main();
} catch {
  console.error('FAIL · Instanța Firebase nu a putut fi eliberată.');
  process.exitCode = 1;
}
