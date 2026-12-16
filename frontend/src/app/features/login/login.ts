import { ChangeDetectionStrategy, Component, inject, signal } from '@angular/core';
import { FirebaseService } from '../../core/firebase/firebase.service';

function loginError(error: unknown): string {
  const code = (error as { code?: string } | null)?.code;
  switch (code) {
    case 'auth/invalid-email': return 'Introdu o adresă de e-mail validă.';
    case 'auth/invalid-credential':
    case 'auth/wrong-password':
    case 'auth/user-not-found':
    case 'auth/user-disabled': return 'Datele de autentificare sunt incorecte sau contul este indisponibil.';
    case 'auth/too-many-requests': return 'Au fost prea multe încercări. Încearcă din nou mai târziu.';
    case 'auth/network-request-failed': return 'Verifică conexiunea la internet și încearcă din nou.';
    default: return 'Autentificarea nu este disponibilă momentan.';
  }
}

@Component({
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <section class="surface login-card" aria-labelledby="login-title">
      <div class="brand"><img src="favicon.svg" alt="" width="40" height="40"> WasteOptima</div>
      <h1 id="login-title">Autentificare</h1>
      @let state = session();
      @if (state.status === 'role-missing' || state.status === 'role-error') {
        <p role="status">
          @if (state.status === 'role-missing') {
            Contul {{ state.user.email }} nu are un rol valid. Contactează responsabilul de proiect pentru acces.
          } @else {
            Rolul contului {{ state.user.email }} nu a putut fi verificat. Contactează responsabilul de proiect.
          }
        </p>
        <button class="primary" type="button" [disabled]="busy()" (click)="logout()">Deconectare</button>
      } @else {
        <form (submit)="submit($event, email.value, password)" [attr.aria-busy]="busy() || state.status === 'loading'">
          <label for="login-email">Adresă de e-mail</label>
          <input #email id="login-email" type="email" name="email" required autocomplete="username">
          <label for="login-password">Parolă</label>
          <div class="password">
            <input #password id="login-password" [type]="visible() ? 'text' : 'password'" name="password"
                   required autocomplete="current-password">
            <button type="button" (click)="visible.set(!visible())" aria-controls="login-password">
              {{ visible() ? 'Ascunde' : 'Afișează' }}
            </button>
          </div>
          <button class="primary" type="submit" [disabled]="busy() || state.status !== 'unauthenticated'">
            {{ busy() || state.status === 'loading' ? 'Se verifică sesiunea…' : 'Autentifică-te' }}
          </button>
        </form>
        @if (state.status === 'configuration-error') {
          <p role="alert">Verifică fișierul local de configurare Firebase și reîncarcă pagina.</p>
        } @else if (state.status === 'error') {
          <p role="alert">Starea autentificării nu este disponibilă. Reîncarcă pagina.</p>
        }
      }
      @if (error()) { <p class="error" role="alert">{{ error() }}</p> }
    </section>
  `,
  styleUrl: './login.scss',
})
export class Login {
  private readonly firebase = inject(FirebaseService);
  protected readonly session = this.firebase.sessionState;
  protected readonly busy = signal(false);
  protected readonly visible = signal(false);
  protected readonly error = signal('');

  protected async submit(event: Event, email: string, passwordInput: HTMLInputElement): Promise<void> {
    event.preventDefault();
    if (this.busy() || this.session().status !== 'unauthenticated') return;
    this.busy.set(true);
    this.error.set('');
    try {
      await this.firebase.login(email, passwordInput.value);
      passwordInput.value = '';
      this.visible.set(false);
    } catch (error) {
      this.error.set(loginError(error));
    } finally {
      this.busy.set(false);
    }
  }

  protected async logout(): Promise<void> {
    if (this.busy()) return;
    this.busy.set(true);
    this.error.set('');
    try {
      await this.firebase.logout();
    } catch {
      this.error.set('Deconectarea nu a reușit. Încearcă din nou.');
    } finally {
      this.busy.set(false);
    }
  }
}
