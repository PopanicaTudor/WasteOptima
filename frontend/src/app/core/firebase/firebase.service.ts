import { DestroyRef, inject, Injectable, signal } from '@angular/core';
import { toObservable } from '@angular/core/rxjs-interop';
import type { User } from 'firebase/auth';
import type { Database } from 'firebase/database';
import { filter, map } from 'rxjs';
import { FIREBASE_INSTANCES } from './firebase.providers';
import { isRole, Role } from './roles';

export type FirebaseSession =
  | { status: 'loading' | 'configuration-error' | 'error' | 'unauthenticated' }
  | { status: 'role-missing' | 'role-error'; user: User }
  | { status: 'authenticated'; user: User; role: Role };

export type FirebaseConnectionState =
  'loading' | 'connected' | 'disconnected' | 'configuration-error' | 'error';

@Injectable({ providedIn: 'root' })
export class FirebaseService {
  private readonly instances = inject(FIREBASE_INSTANCES, { optional: true });
  private readonly configured = this.instances && Promise.all([
    this.instances, import('firebase/auth'), import('firebase/database'),
  ]);
  private readonly session = signal<FirebaseSession>({ status: 'loading' });
  private readonly connection = signal<FirebaseConnectionState>('loading');
  readonly sessionState = this.session.asReadonly();
  readonly settledSession = toObservable(this.sessionState).pipe(
    map(() => this.sessionState()),
    filter((state) => state.status !== 'loading'),
  );
  readonly connectionState = this.connection.asReadonly();

  constructor() {
    const destroyRef = inject(DestroyRef);
    if (!this.configured) {
      this.setConfigurationError();
      return;
    }

    const unsubscribes: (() => void)[] = [];
    let stopRole: (() => void) | undefined;
    destroyRef.onDestroy(() => {
      stopRole?.();
      for (const unsubscribe of unsubscribes) {
        unsubscribe();
      }
    });

    void this.configured.then(([
      { auth, database }, { onAuthStateChanged }, databaseSdk,
    ]) => {
      if (destroyRef.destroyed) {
        return;
      }
      try {
        unsubscribes.push(onAuthStateChanged(auth, (user) => {
          stopRole?.();
          stopRole = undefined;
          if (user) {
            stopRole = this.watchRole(database, user, databaseSdk);
          } else {
            this.session.set({ status: 'unauthenticated' });
          }
        }, () => {
          stopRole?.();
          this.session.set({ status: 'error' });
        }));
      } catch {
        this.session.set({ status: 'error' });
      }
      try {
        const { onValue, ref } = databaseSdk;
        unsubscribes.push(onValue(ref(database, '.info/connected'), (snapshot) => {
          this.connection.set(snapshot.val() === true ? 'connected' : 'disconnected');
        }, () => this.connection.set('error')));
      } catch {
        this.connection.set('error');
      }
    }, () => {
      if (!destroyRef.destroyed) {
        this.setConfigurationError();
      }
    });
  }

  async login(email: string, password: string): Promise<void> {
    if (!this.configured) throw new Error('Firebase is unavailable.');
    const [{ auth }, { signInWithEmailAndPassword }] = await this.configured;
    await signInWithEmailAndPassword(auth, email.trim(), password);
  }

  async logout(): Promise<void> {
    if (!this.configured) throw new Error('Firebase is unavailable.');
    const [{ auth }, { signOut }] = await this.configured;
    await signOut(auth);
  }

  async getIdToken(signal: AbortSignal): Promise<string> {
    signal.throwIfAborted();
    const session = this.session();
    if (session.status !== 'authenticated') throw new Error('Firebase session required.');

    let cancel!: () => void;
    const aborted = new Promise<never>((_, reject) => {
      cancel = () => reject(signal.reason);
      signal.addEventListener('abort', cancel, { once: true });
    });
    try {
      const token = await Promise.race([session.user.getIdToken(), aborted]);
      signal.throwIfAborted();
      const current = this.session();
      if (current.status !== 'authenticated' || current.user !== session.user || current.role !== session.role) {
        throw new Error('Firebase session changed.');
      }
      return token;
    } finally {
      signal.removeEventListener('abort', cancel);
    }
  }

  private watchRole(database: Database, user: User, { onValue, ref }: typeof import('firebase/database')): () => void {
    this.session.set({ status: 'loading' });
    let active = true;
    const failed = () => {
      clearTimeout(timeout);
      if (active) this.session.set({ status: 'role-error', user });
    };
    const timeout = setTimeout(failed, 10_000);
    let unsubscribe: (() => void) | undefined;
    try {
      unsubscribe = onValue(ref(database, `user_roles/${user.uid}`), (snapshot) => {
        clearTimeout(timeout);
        if (!active) return;
        const role: unknown = snapshot.val();
        this.session.set(isRole(role) ? { status: 'authenticated', user, role } : { status: 'role-missing', user });
      }, failed);
    } catch {
      failed();
    }
    return () => {
      active = false;
      clearTimeout(timeout);
      unsubscribe?.();
    };
  }

  private setConfigurationError(): void {
    this.session.set({ status: 'configuration-error' });
    this.connection.set('configuration-error');
  }
}
