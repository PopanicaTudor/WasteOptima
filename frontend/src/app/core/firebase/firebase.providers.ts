import { DOCUMENT, inject, InjectionToken, Provider } from '@angular/core';
import type { FirebaseApp, FirebaseOptions } from 'firebase/app';
import type { Auth } from 'firebase/auth';
import type { Database } from 'firebase/database';

const APP_NAME = 'wasteoptima';
const REQUIRED_FIELDS = ['apiKey', 'authDomain', 'databaseURL', 'projectId', 'appId'] as const;
const CONFIGURATION_ERROR = 'Firebase Web configuration is missing or invalid.';

export interface FirebaseInstances {
  app: FirebaseApp;
  auth: Auth;
  database: Database;
}

export const FIREBASE_INSTANCES = new InjectionToken<Promise<FirebaseInstances>>('Firebase instances');

export function provideFirebase(): Provider {
  return {
    provide: FIREBASE_INSTANCES,
    useFactory: () => loadFirebase(new URL('config/firebase.local.json', inject(DOCUMENT).baseURI)),
  };
}

async function loadFirebase(url: URL): Promise<FirebaseInstances> {
  const response = await fetch(url, { signal: AbortSignal.timeout(10_000) });
  if (!response.ok) {
    throw new Error(CONFIGURATION_ERROR);
  }
  return initializeFirebase(await response.json());
}

export async function initializeFirebase(configuration: unknown): Promise<FirebaseInstances> {
  const options = validateConfiguration(configuration);
  const [{ getApps, initializeApp }, { getAuth }, { getDatabase }] = await Promise.all([
    import('firebase/app'),
    import('firebase/auth'),
    import('firebase/database'),
  ]);
  const existing = getApps().find((app) => app.name === APP_NAME);
  if (existing && REQUIRED_FIELDS.some((field) => existing.options[field] !== options[field])) {
    throw new Error('Firebase already has a different configuration. Reload the page.');
  }
  const app = existing ?? initializeApp(options, APP_NAME);
  return { app, auth: getAuth(app), database: getDatabase(app) };
}

function validateConfiguration(configuration: unknown): FirebaseOptions {
  if (typeof configuration !== 'object' || configuration === null) {
    throw new Error(CONFIGURATION_ERROR);
  }
  const values = configuration as Record<string, unknown>;
  const options: FirebaseOptions = {};
  for (const field of REQUIRED_FIELDS) {
    const raw = values[field];
    const value = typeof raw === 'string' ? raw.trim() : '';
    if (!value || value.startsWith('REPLACE_WITH_')) {
      throw new Error(CONFIGURATION_ERROR);
    }
    options[field] = value;
  }

  const database = URL.parse(options.databaseURL ?? '');
  if (database?.protocol !== 'https:' ||
      !/\.(firebaseio\.com|firebasedatabase\.app)$/.test(database.hostname) ||
      database.username || database.password || database.port ||
      database.pathname !== '/' || database.search || database.hash) {
    throw new Error(CONFIGURATION_ERROR);
  }
  return options;
}
