/**
 * Pantalla «Accesos» (solo superusuarios, ADR-0042, ADR-0043 y ADR-0047):
 * quién puede entrar al transcriptor.
 *
 * - Arriba, el interruptor «Pedir código de Microsoft Authenticator al entrar»
 *   (`LoginSettings`): apagado, basta usuario y contraseña.
 * - Cada persona trae su **llave de API** (`ApiKeyRow`) para conectarla con
 *   el resto de Oráculo: se ve completa una sola vez, al generarla (ADR-0120).
 *
 * - «+ Nueva persona» da de alta a alguien con una contraseña temporal, que
 *   se muestra una sola vez; al entrar la cambia y conecta su Authenticator.
 * - Cada persona muestra su rol, si está activa, si su contraseña es
 *   temporal, si ya conectó Microsoft Authenticator y si está bloqueada.
 * - «Editar» cambia nombre, correo, rol o la desactiva, y tiene la sección
 *   «Seguridad»: restablecer contraseña o reiniciar autenticador.
 * - «Llaves de sistema» son para otros programas (no para personas).
 * - «Créditos» (`Credits/CreditsAdmin`; del localizador): aprobar o rechazar
 *   las solicitudes de créditos, asignar los de cada persona y poner el
 *   precio del minuto de audio (ADR-0005).
 * - «Bitácora» (`AuditTrail`): quién entró, quién generó cada llave y
 *   quién subió, leyó o cambió algo, con la hora y desde dónde.
 *
 * Viene de «Accesos» del localizador, sin la pestaña «Búsquedas» (las
 * consultas de cada persona; aquí no hay consultas).
 *
 * Rediseño de la F9 (maqueta `docs/maqueta/rediseno-f9.html`): la portada
 * sobre el piso de ondas con cuántas personas hay y cuántas están activas, y
 * cada persona en una ficha con sus iniciales.
 *
 * No hace: no aplica reglas (el servidor impide, por ejemplo, quitarte tu
 * propio rol o dejar el sistema sin superusuario).
 */
import { type CSSProperties, useState } from 'react';

import {
  useAccessUsers,
  useAuthSettings,
  useCreateUser,
  useUpdateUser,
} from '../../hooks/useAccess';
import { usePasswordLogin } from '../../hooks/useAppConfig';
import { useMe } from '../../hooks/useAuth';
import type { AccessUser } from '../../services/access';
import { type AccessView, useAccessStore } from '../../store/access';
import { Modal } from '../Deliveries/Modal';
import { formatMexicoCity } from '../../ui/dates';
import { HudButton } from '../ui/HudButton';
import { HudChip } from '../ui/HudChip';
import { HudSegmented } from '../ui/HudSegmented';
import { initials } from '../../ui/cases';
import { ACCESS_TEXTS, CREDIT_TEXTS } from '../../ui/texts';
import { CountUp } from '../ui/CountUp';
import { SectionCover } from '../ui/SectionCover';
import { SectionHeading } from '../ui/SectionHeading';
import { ApiKeyRow } from './ApiKeyRow';
import { AuditTrail } from './AuditTrail';
import { CreditsAdmin } from '../Credits/CreditsAdmin';
import { LoginSettings } from './LoginSettings';
import { SecurityActions } from './SecurityActions';
import { TemporaryPasswordNotice } from './TemporaryPasswordNotice';
import { UserForm, type UserFormValues } from './UserForm';
import { UserKeys } from './UserKeys';

// Las entradas escalonadas se cortan aquí: una lista larga no debe tardar en aparecer.
const MAX_STAGGER = 12;

const VIEWS: readonly { value: AccessView; label: string }[] = [
  { value: 'personas', label: 'Personas' },
  { value: 'creditos', label: CREDIT_TEXTS.tab },
  { value: 'bitacora', label: 'Bitácora' },
];

function UserItem({
  user,
  index,
  isSelf,
  open,
  onToggle,
  onEdit,
}: {
  user: AccessUser;
  index: number;
  isSelf: boolean;
  open: boolean;
  onToggle: () => void;
  onEdit: () => void;
}) {
  // Contraseña y código solo importan con la entrada con contraseña (ADR-0121).
  const passwordLogin = usePasswordLogin();
  // «Sin Authenticator» solo importa si al entrar se pide el código.
  const totpSetting = useAuthSettings().data?.totp_required ?? false;
  const totpRequired = passwordLogin && totpSetting;
  return (
    <li>
      <div
        className={`f9-ficha f9-viva f9-persona px-5 py-4 ${user.is_active ? '' : 'opacity-70'}`}
        style={{ '--i': Math.min(index, MAX_STAGGER) } as CSSProperties}
      >
        <div className="flex flex-wrap items-center gap-x-5 gap-y-3">
          <span className="f9-mono" aria-hidden="true">
            {initials(user.display_name)}
          </span>
          <div className="min-w-0 flex-1 basis-60">
            <p className="font-medium text-slate-50">
              {user.display_name}
              {isSelf && <span className="ml-2 text-xs text-sky-300">(tú)</span>}
            </p>
            <p className="mt-0.5 font-mono text-xs text-slate-400">
              {user.username}
              {user.email ? ` · ${user.email}` : ''}
            </p>
            <p className="mt-0.5 text-[11px] text-slate-500">
              {user.last_seen_at
                ? `Última entrada: ${formatMexicoCity(user.last_seen_at)}`
                : 'Todavía no entra'}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <HudChip tone={user.role === 'superuser' ? 'cyan' : 'slate'}>
              {user.role === 'superuser' ? 'Superusuario' : 'Usuario'}
            </HudChip>
            <HudChip tone={user.is_active ? 'green' : 'slate'} dot>
              {user.is_active ? 'Activa' : 'Desactivada'}
            </HudChip>
            {passwordLogin && user.must_change_password && (
              <HudChip tone="amber">Contraseña temporal</HudChip>
            )}
            {totpRequired && !user.totp_enrolled && (
              <HudChip tone="slate">Sin Authenticator</HudChip>
            )}
            {user.locked_until && (
              <HudChip tone="rose">Bloqueada hasta {formatMexicoCity(user.locked_until)}</HudChip>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <HudButton size="sm" variant="ghost" aria-expanded={open} onClick={onToggle}>
              {open ? 'Ocultar llaves' : `Llaves de sistema (${String(user.active_keys)})`}
            </HudButton>
            <HudButton size="sm" onClick={onEdit}>
              Editar
            </HudButton>
          </div>
        </div>
        <ApiKeyRow user={user} />
        {open && <UserKeys user={user} />}
      </div>
    </li>
  );
}

function toValues(user: AccessUser): UserFormValues {
  return {
    username: user.username,
    display_name: user.display_name,
    email: user.email ?? '',
    role: user.role,
    is_active: user.is_active,
  };
}

export function AccessPage() {
  const passwordLogin = usePasswordLogin();
  const me = useMe().data;
  const users = useAccessUsers();
  const create = useCreateUser();
  const update = useUpdateUser();
  const [creating, setCreating] = useState(false);
  const [editing, setEditing] = useState<AccessUser | null>(null);
  const [openId, setOpenId] = useState<number | null>(null);
  const view = useAccessStore((s) => s.view);
  const setView = useAccessStore((s) => s.setView);
  // La contraseña temporal recién creada: solo vive en este aviso.
  const [temporary, setTemporary] = useState<{
    password: string;
    owner: string;
    username: string;
  } | null>(null);
  const list = users.data ?? [];
  const activeCount = list.filter((user) => user.is_active).length;

  return (
    <div className="seccion-tactil h-full overflow-y-auto px-4 py-8 sm:px-8">
      <div className="mx-auto max-w-5xl">
        <SectionCover>
          <SectionHeading
            kicker="Solo superusuarios"
            title="Accesos"
            description="Quién puede entrar al transcriptor, la llave de API de cada persona para conectarla con el resto de Oráculo, sus créditos y la bitácora de lo que pasa."
            actions={
              view === 'personas' && (
                <HudButton
                  variant="solid"
                  size="sm"
                  onClick={() => {
                    create.reset();
                    setCreating(true);
                  }}
                >
                  + Nueva persona
                </HudButton>
              )
            }
          />
          {users.data && (
            <p className="f9-portada-cifras">
              <span>
                <CountUp value={list.length} />
                <span className="f9-etq">{ACCESS_TEXTS.peopleNoun(list.length)}</span>
              </span>
              <span>
                <CountUp value={activeCount} />
                <span className="f9-etq">{ACCESS_TEXTS.activeNoun(activeCount)}</span>
              </span>
            </p>
          )}
          <div className="mt-6">
            <HudSegmented label="Qué ver" options={VIEWS} value={view} onChange={setView} />
          </div>
        </SectionCover>
        {view === 'creditos' && me ? (
          <CreditsAdmin me={me} people={list} />
        ) : view === 'bitacora' ? (
          <AuditTrail people={list} />
        ) : (
          <>
            {passwordLogin && <LoginSettings />}
            {users.isPending && <p className="mt-6 text-sm text-slate-400">Cargando…</p>}
            {users.error && <p className="mt-6 text-sm text-rose-300">{users.error.message}</p>}
            <ul className="mt-6 space-y-3">
              {list.map((user, index) => (
                <UserItem
                  key={user.id}
                  user={user}
                  index={index}
                  isSelf={user.username === me?.username}
                  open={openId === user.id}
                  onToggle={() => {
                    setOpenId(openId === user.id ? null : user.id);
                  }}
                  onEdit={() => {
                    update.reset();
                    setEditing(user);
                  }}
                />
              ))}
            </ul>
          </>
        )}
      </div>
      {creating && (
        <Modal
          title="Nueva persona"
          onClose={() => {
            setCreating(false);
          }}
        >
          <UserForm
            editing={false}
            pending={create.isPending}
            error={create.error}
            onCancel={() => {
              setCreating(false);
            }}
            onSubmit={(values) => {
              create.mutate(
                {
                  username: values.username,
                  display_name: values.display_name,
                  email: values.email.trim() || null,
                  role: values.role,
                },
                {
                  onSuccess: (created) => {
                    setCreating(false);
                    // Sin contraseña, lo que sigue es «Generar llave» en su renglón.
                    if (!passwordLogin) return;
                    setTemporary({
                      password: created.temporary_password,
                      owner: created.user.display_name,
                      username: created.user.username,
                    });
                  },
                },
              );
            }}
          />
        </Modal>
      )}
      {editing && (
        <Modal
          title={`Editar a ${editing.display_name}`}
          onClose={() => {
            setEditing(null);
          }}
        >
          <UserForm
            editing
            isSelf={editing.username === me?.username}
            initial={toValues(editing)}
            pending={update.isPending}
            error={update.error}
            onCancel={() => {
              setEditing(null);
            }}
            onSubmit={(values) => {
              update.mutate(
                {
                  id: editing.id,
                  patch: {
                    display_name: values.display_name,
                    email: values.email.trim(),
                    role: values.role,
                    is_active: values.is_active,
                  },
                },
                {
                  onSuccess: () => {
                    setEditing(null);
                  },
                },
              );
            }}
          />
          <SecurityActions
            user={editing}
            isSelf={editing.username === me?.username}
            passwordLogin={passwordLogin}
            onDeleted={() => {
              setEditing(null);
            }}
            onTemporaryPassword={(password) => {
              setTemporary({
                password,
                owner: editing.display_name,
                username: editing.username,
              });
              setEditing(null);
            }}
          />
        </Modal>
      )}
      {temporary && (
        <TemporaryPasswordNotice
          password={temporary.password}
          owner={temporary.owner}
          username={temporary.username}
          onClose={() => {
            setTemporary(null);
          }}
        />
      )}
    </div>
  );
}
