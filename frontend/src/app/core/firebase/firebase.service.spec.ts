import { inject } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { FIREBASE_INSTANCES, initializeFirebase, provideFirebase } from './firebase.providers';
import { FirebaseService } from './firebase.service';

const sdk = vi.hoisted(() => ({
  getApps: vi.fn(),
  initializeApp: vi.fn(),
  getAuth: vi.fn(),
  getDatabase: vi.fn(),
  onAuthStateChanged: vi.fn(),
  signInWithEmailAndPassword: vi.fn(),
  signOut: vi.fn(),
  ref: vi.fn(),
  onValue: vi.fn(),
}));

vi.mock('firebase/app', () => ({
  getApps: sdk.getApps,
  initializeApp: sdk.initializeApp,
}));
vi.mock('firebase/auth', () => ({
  getAuth: sdk.getAuth,
  onAuthStateChanged: sdk.onAuthStateChanged,
  signInWithEmailAndPassword: sdk.signInWithEmailAndPassword,
  signOut: sdk.signOut,
}));
vi.mock('firebase/database', () => ({
  getDatabase: sdk.getDatabase,
  ref: sdk.ref,
  onValue: sdk.onValue,
}));

const options = {
  apiKey: 'example-test-api-key',
  authDomain: 'example-test.firebaseapp.com',
  databaseURL: 'https://example-test.firebaseio.com',
  projectId: 'example-test',
  appId: 'example-test-app',
};
const app = { name: 'wasteoptima', options };
const instances = { app, auth: { name: 'auth' }, database: { name: 'database' } };
const unsubscribeAuth = vi.fn();
const unsubscribeDatabase = vi.fn();

beforeEach(() => {
  vi.resetAllMocks();
  sdk.getApps.mockReturnValue([]);
  sdk.initializeApp.mockReturnValue(app);
  sdk.getAuth.mockReturnValue(instances.auth);
  sdk.getDatabase.mockReturnValue(instances.database);
  sdk.onAuthStateChanged.mockReturnValue(unsubscribeAuth);
  sdk.onValue.mockReturnValue(unsubscribeDatabase);
});

afterEach(() => {
  TestBed.resetTestingModule();
  vi.unstubAllGlobals();
});

describe('Firebase providers', () => {
  it('initializes App, Auth and RTDB and reuses the app on subsequent initialization', async () => {
    expect(await initializeFirebase(options)).toEqual(instances);
    sdk.getApps.mockReturnValue([app]);
    expect(await initializeFirebase(options)).toEqual(instances);

    expect(sdk.initializeApp).toHaveBeenCalledExactlyOnceWith(options, 'wasteoptima');
    expect(sdk.getAuth).toHaveBeenCalledWith(app);
    expect(sdk.getDatabase).toHaveBeenCalledWith(app);
  });

  it('exposes and caches the configured Firebase instances through Angular DI', async () => {
    const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify(options)));
    vi.stubGlobal('fetch', fetch);
    TestBed.configureTestingModule({ providers: [provideFirebase()] });

    const configured = TestBed.runInInjectionContext(() => inject(FIREBASE_INSTANCES));
    expect(TestBed.inject(FIREBASE_INSTANCES)).toBe(configured);
    expect(await configured).toEqual(instances);
    expect(fetch).toHaveBeenCalledOnce();
    expect(fetch.mock.calls[0][0].pathname).toBe('/config/firebase.local.json');
  });

  it('rejects a missing local file before initializing the SDK', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(null, { status: 404 })));
    TestBed.configureTestingModule({ providers: [provideFirebase()] });
    await expect(TestBed.inject(FIREBASE_INSTANCES)).rejects.toThrow('missing or invalid');
    expect(sdk.initializeApp).not.toHaveBeenCalled();
  });

  it.each([
    null,
    { ...options, apiKey: 'REPLACE_WITH_WEB_API_KEY' },
    { ...options, databaseURL: 'https://example.invalid' },
  ])('rejects incomplete or invalid settings before initializing the SDK', async (invalid) => {
    await expect(initializeFirebase(invalid)).rejects.toThrow('missing or invalid');
    expect(sdk.initializeApp).not.toHaveBeenCalled();
  });

  it('rejects an existing app configured for a different project', async () => {
    sdk.getApps.mockReturnValue([{ ...app, options: { ...options, projectId: 'another-project' } }]);
    await expect(initializeFirebase(options)).rejects.toThrow('different configuration');
    expect(sdk.getAuth).not.toHaveBeenCalled();
    expect(sdk.getDatabase).not.toHaveBeenCalled();
  });
});

describe('FirebaseService', () => {
  function createService(configuration = Promise.resolve(instances)) {
    TestBed.configureTestingModule({
      providers: [FirebaseService, { provide: FIREBASE_INSTANCES, useValue: configuration }],
    });
    return TestBed.inject(FirebaseService);
  }

  it('reports the initial signed-out state and later authentication changes', async () => {
    const service = createService();
    expect(service.sessionState()).toEqual({ status: 'loading' });
    await vi.waitFor(() => expect(sdk.onAuthStateChanged).toHaveBeenCalledOnce());

    const onUser = sdk.onAuthStateChanged.mock.calls[0][1];
    onUser(null);
    expect(service.sessionState()).toEqual({ status: 'unauthenticated' });

    const user = { uid: 'test-user' };
    onUser(user);
    expect(service.sessionState()).toEqual({ status: 'loading' });
    expect(sdk.ref).toHaveBeenLastCalledWith(instances.database, 'user_roles/test-user');
    sdk.onValue.mock.calls[1][1]({ val: () => 'analyst' });
    expect(service.sessionState()).toEqual({ status: 'authenticated', user, role: 'analyst' });
    sdk.onValue.mock.calls[1][1]({ val: () => null });
    expect(service.sessionState()).toEqual({ status: 'role-missing', user });
  });

  it('rejects unknown roles and ignores a previous account’s delayed role response', async () => {
    const service = createService();
    await vi.waitFor(() => expect(sdk.onAuthStateChanged).toHaveBeenCalledOnce());
    const onUser = sdk.onAuthStateChanged.mock.calls[0][1];
    onUser({ uid: 'first' });
    const previousRole = sdk.onValue.mock.calls[1][1];
    const user = { uid: 'second' };
    onUser(user);
    previousRole({ val: () => 'administrator' });
    expect(service.sessionState()).toEqual({ status: 'loading' });

    const [, role, denied] = sdk.onValue.mock.calls[2];
    role({ val: () => 'owner' });
    expect(service.sessionState()).toEqual({ status: 'role-missing', user });
    denied();
    expect(service.sessionState()).toEqual({ status: 'role-error', user });
    onUser(null);
    role({ val: () => 'administrator' });
    expect(service.sessionState()).toEqual({ status: 'unauthenticated' });
  });

  it('delegates login and logout to Firebase Auth using the existing instance', async () => {
    const service = createService();
    await service.login('  demo@example.test  ', ' demo password ');
    await service.logout();
    expect(sdk.signInWithEmailAndPassword).toHaveBeenCalledExactlyOnceWith(instances.auth, 'demo@example.test', ' demo password ');
    expect(sdk.signOut).toHaveBeenCalledExactlyOnceWith(instances.auth);
  });

  it('uses only .info/connected and updates the state on connection changes', async () => {
    const service = createService();
    expect(service.connectionState()).toBe('loading');
    await vi.waitFor(() => expect(sdk.onValue).toHaveBeenCalledOnce());
    expect(sdk.ref).toHaveBeenCalledExactlyOnceWith(instances.database, '.info/connected');

    const [, onConnection, onError] = sdk.onValue.mock.calls[0];
    onConnection({ val: () => false });
    expect(service.connectionState()).toBe('disconnected');
    onConnection({ val: () => true });
    expect(service.connectionState()).toBe('connected');
    onConnection({ val: () => false });
    expect(service.connectionState()).toBe('disconnected');
    onError();
    expect(service.connectionState()).toBe('error');
  });

  it('reports configuration errors without starting either listener', async () => {
    const service = createService(Promise.reject(new Error('Invalid settings')));
    await vi.waitFor(() => expect(service.sessionState().status).toBe('configuration-error'));

    expect(service.sessionState()).toEqual({ status: 'configuration-error' });
    expect(service.connectionState()).toBe('configuration-error');
    expect(sdk.onAuthStateChanged).not.toHaveBeenCalled();
    expect(sdk.onValue).not.toHaveBeenCalled();
  });

  it('unsubscribes authentication, connection and role listeners when destroyed', async () => {
    const unsubscribeRole = vi.fn();
    sdk.onValue.mockReturnValueOnce(unsubscribeDatabase).mockReturnValueOnce(unsubscribeRole);
    createService();
    await vi.waitFor(() => expect(sdk.onAuthStateChanged).toHaveBeenCalledOnce());
    sdk.onAuthStateChanged.mock.calls[0][1]({ uid: 'test-user' });
    TestBed.resetTestingModule();

    expect(unsubscribeAuth).toHaveBeenCalledOnce();
    expect(unsubscribeDatabase).toHaveBeenCalledOnce();
    expect(unsubscribeRole).toHaveBeenCalledOnce();
  });

  it('skips listener registration when destroyed during initialization', async () => {
    createService();
    TestBed.resetTestingModule();
    await Promise.all([import('firebase/auth'), import('firebase/database')]);

    expect(sdk.onAuthStateChanged).not.toHaveBeenCalled();
    expect(sdk.onValue).not.toHaveBeenCalled();
  });
});
