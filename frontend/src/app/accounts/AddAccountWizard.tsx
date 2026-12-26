'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import {
  IconCheck,
  IconChevronDown,
  IconChevronLeft,
  IconSearch,
  IconUpload,
} from '@/components/icons';
import { Field, Modal, Notice, Spinner } from '@/components/ui/Primitives';
import { api, TgAccount } from '@/lib/api';
import {
  COUNTRIES,
  Country,
  countryFromDigits,
  defaultCountry,
  flagUrl,
  formatNational,
  nationalLength,
} from '@/lib/countries';

type Step = 'phone' | 'country' | 'code' | 'password' | 'success';

function readApiError(e: unknown): { code: string; message: string } {
  const fallback = { code: 'error', message: 'Не удалось выполнить' };
  if (!(e instanceof Error)) return fallback;
  try {
    const parsed = JSON.parse(e.message) as { detail?: unknown };
    const d = parsed.detail;
    if (d && typeof d === 'object' && 'message' in d) {
      const obj = d as { code?: string; message: string };
      return { code: obj.code || 'error', message: obj.message };
    }
    if (typeof d === 'string') return { code: 'error', message: d };
  } catch {
    /* plain text */
  }
  return { code: 'error', message: e.message.slice(0, 240) };
}

function applyPhoneInput(raw: string, current: Country): { country: Country; national: string } {
  let digits = raw.replace(/\D/g, '');
  if (raw.trim().startsWith('+') || (digits.startsWith('7') && digits.length >= 11)) {
    const found = countryFromDigits(digits);
    if (found) {
      return {
        country: found,
        national: digits.slice(found.dial.length).slice(0, nationalLength(found.dial)),
      };
    }
  }
  if (current.dial === '7' && digits.startsWith('8') && digits.length >= 11) {
    digits = digits.slice(1);
  }
  return { country: current, national: digits.slice(0, nationalLength(current.dial)) };
}

export function AddAccountWizard({
  open,
  onClose,
  onCreated,
}: {
  open: boolean;
  onClose: () => void;
  onCreated: (account: TgAccount) => void;
}) {
  const [step, setStep] = useState<Step>('phone');
  const [dir, setDir] = useState<'fwd' | 'back'>('fwd');
  const [label, setLabel] = useState('');
  const [country, setCountry] = useState<Country>(() => defaultCountry());
  const [national, setNational] = useState('');
  const [countryQuery, setCountryQuery] = useState('');
  const [loginId, setLoginId] = useState('');
  const [masked, setMasked] = useState('');
  const [codeLen, setCodeLen] = useState(5);
  const [digits, setDigits] = useState<string[]>([]);
  const [otpState, setOtpState] = useState<'idle' | 'bad' | 'ok'>('idle');
  const [shake, setShake] = useState(0);
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [dropOver, setDropOver] = useState(false);
  const [resendLeft, setResendLeft] = useState(0);
  const [doneName, setDoneName] = useState('');
  const fileRef = useRef<HTMLInputElement>(null);
  const otpRefs = useRef<(HTMLInputElement | null)[]>([]);
  const loginRef = useRef('');

  const phone = `+${country.dial}${national}`;
  const anim = dir === 'fwd' ? 'cf-step-fwd' : 'cf-step-back';

  const filteredCountries = useMemo(() => {
    const q = countryQuery.trim().toLowerCase();
    if (!q) return COUNTRIES;
    return COUNTRIES.filter(
      (c) =>
        c.name.toLowerCase().includes(q) ||
        c.dial.includes(q) ||
        c.iso.includes(q) ||
        `+${c.dial}`.includes(q),
    );
  }, [countryQuery]);

  const go = (next: Step, direction: 'fwd' | 'back' = 'fwd') => {
    setDir(direction);
    setError('');
    setStep(next);
  };

  const reset = () => {
    if (loginRef.current) {
      api.loginCancel(loginRef.current).catch(() => undefined);
    }
    loginRef.current = '';
    setStep('phone');
    setDir('fwd');
    setLabel('');
    setCountry(defaultCountry());
    setNational('');
    setCountryQuery('');
    setLoginId('');
    setMasked('');
    setCodeLen(5);
    setDigits([]);
    setOtpState('idle');
    setPassword('');
    setBusy(false);
    setError('');
    setDoneName('');
  };

  useEffect(() => {
    if (open) reset();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  useEffect(() => {
    if (resendLeft <= 0) return;
    const t = setTimeout(() => setResendLeft((n) => n - 1), 1000);
    return () => clearTimeout(t);
  }, [resendLeft]);

  const finish = (account: TgAccount) => {
    setDoneName(account.label);
    go('success');
    window.setTimeout(() => onCreated(account), 1100);
  };

  const sendCode = async () => {
    if (!label.trim()) {
      setError('Укажите название аккаунта');
      return;
    }
    if (national.replace(/\D/g, '').length < 8) {
      setError('Введите номер телефона');
      return;
    }
    setBusy(true);
    setError('');
    try {
      if (loginRef.current) await api.loginCancel(loginRef.current).catch(() => undefined);
      const r = await api.loginStart({ label: label.trim(), phone });
      loginRef.current = r.login_id;
      setLoginId(r.login_id);
      setMasked(r.phone_masked);
      setCodeLen(r.code_length);
      setDigits(Array.from({ length: r.code_length }, () => ''));
      setOtpState('idle');
      setResendLeft(60);
      go('code');
      window.setTimeout(() => otpRefs.current[0]?.focus(), 280);
    } catch (e) {
      setError(readApiError(e).message);
    } finally {
      setBusy(false);
    }
  };

  const failCode = (msg: string) => {
    setOtpState('bad');
    setShake((n) => n + 1);
    setError(msg);
    window.setTimeout(() => {
      setDigits(Array.from({ length: codeLen }, () => ''));
      setOtpState('idle');
      otpRefs.current[0]?.focus();
    }, 700);
  };

  const submitCode = async (code: string) => {
    if (busy || otpState === 'ok') return;
    setBusy(true);
    setError('');
    try {
      const r = await api.loginVerify({ login_id: loginId, code });
      if (r.needs_password) {
        setOtpState('ok');
        window.setTimeout(() => go('password'), 380);
        return;
      }
      if (r.account) {
        setOtpState('ok');
        window.setTimeout(() => finish(r.account as TgAccount), 420);
        return;
      }
      failCode('Неверный код');
    } catch (e) {
      const err = readApiError(e);
      if (err.code === 'invalid_code') failCode(err.message);
      else setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const onOtp = (index: number, value: string) => {
    const clean = value.replace(/\D/g, '');
    if (clean.length > 1) {
      const next = Array.from({ length: codeLen }, (_, i) => clean[i] || '');
      setDigits(next);
      setOtpState('idle');
      const last = Math.min(clean.length, codeLen) - 1;
      otpRefs.current[last]?.focus();
      if (clean.length >= codeLen) submitCode(clean.slice(0, codeLen));
      return;
    }
    const next = [...digits];
    next[index] = clean.slice(-1);
    setDigits(next);
    setOtpState('idle');
    if (clean && index < codeLen - 1) otpRefs.current[index + 1]?.focus();
    const joined = next.join('');
    if (joined.length === codeLen && next.every(Boolean)) submitCode(joined);
  };

  const onOtpKey = (index: number, e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Backspace' && !digits[index] && index > 0) {
      otpRefs.current[index - 1]?.focus();
    }
  };

  const sendPassword = async () => {
    if (!password.trim()) {
      setError('Введите облачный пароль');
      return;
    }
    setBusy(true);
    setError('');
    try {
      const r = await api.loginPassword({ login_id: loginId, password: password.trim() });
      finish(r.account);
    } catch (e) {
      setError(readApiError(e).message);
    } finally {
      setBusy(false);
    }
  };

  const importFile = async (file: File) => {
    if (!label.trim()) {
      setError('Сначала укажите название аккаунта');
      return;
    }
    const name = file.name.toLowerCase();
    if (!name.endsWith('.session')) {
      setError('Нужен файл сессии Telethon (.session)');
      return;
    }
    setBusy(true);
    setError('');
    try {
      const acc = await api.importSession(label.trim(), file);
      finish(acc);
    } catch (e) {
      setError(readApiError(e).message);
    } finally {
      setBusy(false);
    }
  };

  const close = () => {
    if (busy && step !== 'success') return;
    if (loginRef.current) api.loginCancel(loginRef.current).catch(() => undefined);
    loginRef.current = '';
    onClose();
  };

  const titles: Record<Step, { title: string; description?: string }> = {
    phone: { title: 'Новый аккаунт', description: 'Войдите по номеру или загрузите готовую сессию' },
    country: { title: 'Страна', description: 'Код подставится сам' },
    code: { title: 'Код из Telegram', description: masked ? `Отправили на ${masked}` : undefined },
    password: { title: 'Облачный пароль', description: 'На аккаунте включена двухэтапная проверка' },
    success: { title: 'Готово' },
  };

  return (
    <Modal
      open={open}
      onClose={close}
      width={440}
      title={titles[step].title}
      description={titles[step].description}
    >
      {step === 'phone' && (
        <div className={anim}>
          <div className="grid gap-4">
            <Field label="Название">
              <input
                className="cf-input"
                placeholder="Основной аккаунт"
                value={label}
                autoFocus
                onChange={(e) => setLabel(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') sendCode();
                }}
              />
            </Field>
            <Field label="Телефон">
              <div className="cf-phone">
                <button
                  type="button"
                  className="cf-phone-cc"
                  onClick={() => {
                    setCountryQuery('');
                    go('country');
                  }}
                >
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img
                    src={flagUrl(country.iso)}
                    alt=""
                    width={22}
                    height={16}
                    className="rounded-[2px]"
                  />
                  <span className="cf-num text-[15px]">+{country.dial}</span>
                  <IconChevronDown size={13} className="text-fg-muted" />
                </button>
                <input
                  className="cf-phone-input"
                  inputMode="tel"
                  autoComplete="tel-national"
                  placeholder={formatNational(country.dial, '9'.repeat(nationalLength(country.dial)))}
                  value={formatNational(country.dial, national)}
                  onChange={(e) => {
                    const next = applyPhoneInput(e.target.value, country);
                    setCountry(next.country);
                    setNational(next.national);
                  }}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') sendCode();
                  }}
                />
              </div>
            </Field>
            {error && <Notice tone="bad">{error}</Notice>}
            <button
              type="button"
              className="cf-btn-primary w-full"
              disabled={busy}
              onClick={sendCode}
            >
              {busy ? <Spinner size={13} /> : null}
              Далее
            </button>
          </div>

          <div className="relative my-5">
            <div className="absolute inset-x-0 top-1/2 border-t border-border-soft" />
            <span className="relative mx-auto block w-fit bg-bg-elevated px-3 text-[12px] uppercase tracking-wide text-fg-muted">
              или
            </span>
          </div>

          <input
            ref={fileRef}
            type="file"
            accept=".session,application/octet-stream"
            className="hidden"
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) importFile(f);
              e.target.value = '';
            }}
          />
          <button
            type="button"
            className="cf-drop w-full"
            data-over={dropOver}
            disabled={busy}
            onClick={() => fileRef.current?.click()}
            onDragOver={(e) => {
              e.preventDefault();
              setDropOver(true);
            }}
            onDragLeave={() => setDropOver(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDropOver(false);
              const f = e.dataTransfer.files?.[0];
              if (f) importFile(f);
            }}
          >
            {busy ? <Spinner size={16} /> : <IconUpload size={18} />}
            <span className="text-[13.5px] font-medium">Выберите файл сессии на устройстве</span>
            <span className="text-[12px] text-fg-muted">
              .session — проверим авторизацию и подключим
            </span>
          </button>
        </div>
      )}

      {step === 'country' && (
        <div className={anim}>
          <div className="relative mb-3">
            <IconSearch
              size={14}
              className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-fg-muted"
            />
            <input
              className="cf-input"
              style={{ paddingLeft: 36 }}
              placeholder="Поиск"
              value={countryQuery}
              autoFocus
              onChange={(e) => setCountryQuery(e.target.value)}
            />
          </div>
          <div className="cf-scroll max-h-[340px] overflow-y-auto rounded-lg border border-border">
            {filteredCountries.map((c) => (
              <button
                key={`${c.iso}-${c.dial}`}
                type="button"
                className={`flex w-full items-center gap-3 px-3 py-2.5 text-left hover:bg-bg-hover ${
                  c.iso === country.iso && c.dial === country.dial ? 'bg-bg-active' : ''
                }`}
                onClick={() => {
                  setCountry(c);
                  go('phone', 'back');
                }}
              >
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={flagUrl(c.iso)} alt="" width={22} height={16} className="rounded-[2px]" />
                <span className="min-w-0 flex-1 truncate text-[13.5px]">{c.name}</span>
                <span className="cf-num text-[12.5px] text-fg-muted">+{c.dial}</span>
              </button>
            ))}
          </div>
          <button type="button" className="cf-btn-ghost mt-3" onClick={() => go('phone', 'back')}>
            <IconChevronLeft size={14} />
            Назад
          </button>
        </div>
      )}

      {step === 'code' && (
        <div className={anim}>
          <p className="mb-5 text-center text-[13.5px] leading-relaxed text-fg-secondary">
            Введите код из приложения Telegram
          </p>
          <div key={shake} className={`cf-otp ${otpState === 'bad' ? 'cf-shake' : ''}`}>
            {Array.from({ length: codeLen }, (_, i) => (
              <input
                key={i}
                ref={(el) => {
                  otpRefs.current[i] = el;
                }}
                className={`cf-otp-cell ${
                  otpState === 'bad' ? 'cf-otp-bad' : otpState === 'ok' ? 'cf-otp-ok' : ''
                }`}
                inputMode="numeric"
                autoComplete={i === 0 ? 'one-time-code' : 'off'}
                maxLength={codeLen}
                value={digits[i] || ''}
                disabled={otpState !== 'idle'}
                onChange={(e) => onOtp(i, e.target.value)}
                onKeyDown={(e) => onOtpKey(i, e)}
              />
            ))}
          </div>
          {error && <p className="mt-3 text-center text-[12.5px] text-danger">{error}</p>}
          <div className="mt-6 flex items-center justify-between">
            <button type="button" className="cf-btn-ghost cf-btn-sm" onClick={() => go('phone', 'back')}>
              <IconChevronLeft size={13} />
              Назад
            </button>
            <button
              type="button"
              className="cf-btn-ghost cf-btn-sm"
              disabled={busy || resendLeft > 0}
              onClick={async () => {
                setBusy(true);
                try {
                  await api.loginResend(loginId);
                  setResendLeft(60);
                  setDigits(Array.from({ length: codeLen }, () => ''));
                  setOtpState('idle');
                  otpRefs.current[0]?.focus();
                } catch (e) {
                  setError(readApiError(e).message);
                } finally {
                  setBusy(false);
                }
              }}
            >
              {resendLeft > 0 ? `Новый код через ${resendLeft} с` : 'Отправить код ещё раз'}
            </button>
          </div>
        </div>
      )}

      {step === 'password' && (
        <div className={anim}>
          <Field label="Пароль" hint="Тот же, что для входа в Telegram на новых устройствах">
            <input
              className="cf-input"
              type="password"
              autoFocus
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') sendPassword();
              }}
            />
          </Field>
          {error && (
            <div className="mt-3">
              <Notice tone="bad">{error}</Notice>
            </div>
          )}
          <button
            type="button"
            className="cf-btn-primary mt-4 w-full"
            disabled={busy}
            onClick={sendPassword}
          >
            {busy && <Spinner size={13} />}
            Продолжить
          </button>
        </div>
      )}

      {step === 'success' && (
        <div className={`${anim} flex flex-col items-center py-8 text-center`}>
          <div className="grid h-14 w-14 place-items-center rounded-full bg-ok-soft text-ok">
            <IconCheck size={26} />
          </div>
          <p className="mt-4 text-[17px] font-semibold">Успешно добавлен</p>
          <p className="mt-1 text-[13px] text-fg-muted">{doneName}</p>
        </div>
      )}
    </Modal>
  );
}
