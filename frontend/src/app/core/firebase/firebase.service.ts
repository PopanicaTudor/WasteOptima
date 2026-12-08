import { DestroyRef, inject, Injectable, signal } from '@angular/core';
import { onAuthStateChanged } from 'firebase/auth';
import type { User } from 'firebase/auth';
import { onValue, ref } from 'firebase/database';
import { FIREBASE_INSTANCES } from './firebase.providers';

export type FirebaseAuthState =
  | { status: 'loading' | 'configuration-error' | 'error' | 'unauthenticated' }
  | { status: 'authenticated'; user: User };

export type FirebaseConnectionState =
  'loading' | 'connected' | 'disconnected' | 'configuration-error' | 'error';

@Injectable()
export class FirebaseService {
  private readonly auth = signal<FirebaseAuthState>({ status: 'loading' });
  private readonly connection = signal<FirebaseConnectionState>('loading');
  readonly authState = this.auth.asReadonly();
  readonly connectionState = this.connection.asReadonly();

  constructor() {
    const instances = inject(FIREBASE_INSTANCES, { optional: true });
    const destroyRef = inject(DestroyRef);
    if (!instances) {
      this.setConfigurationError();
      return;
    }

    const unsubscribes: (() => void)[] = [];
    destroyRef.onDestroy(() => {
      for (const unsubscribe of unsubscribes) {
        unsubscribe();
      }
    });

    void instances.then(({ auth, database }) => {
      if (destroyRef.destroyed) {
        return;
      }
      try {
        unsubscribes.push(onAuthStateChanged(auth, (user) => {
          this.auth.set(user ? { status: 'authenticated', user } : { status: 'unauthenticated' });
        }));
      } catch {
        this.auth.set({ status: 'error' });
      }
      try {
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

  private setConfigurationError(): void {
    this.auth.set({ status: 'configuration-error' });
    this.connection.set('configuration-error');
  }
}
