'use client';

import React from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import * as z from 'zod';
import { LockIcon, MailIcon, UserIcon } from 'lucide-react';
import toast from 'react-hot-toast';

import { Input } from '@/components/ui/Input';
import { Button } from '@/components/ui/Button';
import { useGetMeQuery, useLoginMutation, useRegisterMutation } from '../api';

const loginSchema = z.object({
  email: z.string().email('Invalid email address'),
  password: z.string().min(6, 'Password must be at least 6 characters'),
});

const registerSchema = loginSchema.extend({
  name: z.string().min(2, 'Name must be at least 2 characters'),
});

type LoginFormData = z.infer<typeof loginSchema>;
type RegisterFormData = z.infer<typeof registerSchema>;

export function LoginForm({ mode = 'login' }: { mode?: 'login' | 'register' }) {
  const isRegister = mode === 'register';
  const router = useRouter();

  const { data: meData } = useGetMeQuery();
  const [login, { isLoading: isLoginLoading }] = useLoginMutation();
  const [register, { isLoading: isRegisterLoading }] = useRegisterMutation();

  const isLoading = isLoginLoading || isRegisterLoading;

  React.useEffect(() => {
    if (meData?.user) {
      router.push('/');
    }
  }, [meData, router]);

  const {
    register: registerField,
    handleSubmit,
    formState: { errors },
  } = useForm<any>({
    resolver: zodResolver(isRegister ? registerSchema : loginSchema),
    defaultValues: {
      name: '',
      email: '',
      password: '',
    },
  });

  const onSubmit = async (data: any) => {
    try {
      if (isRegister) {
        await register(data).unwrap();
        toast.success('Account created successfully!');
      } else {
        await login({ email: data.email, password: data.password }).unwrap();
        toast.success('Welcome back!');
      }
      router.push('/');
    } catch (err: any) {
      toast.error(err.data?.error || (isRegister ? 'Registration failed' : 'Login failed'));
    }
  };

  return (
    <div className="min-h-screen text-zinc-900 flex flex-col md:flex-row">
      {/* Left Hero Brand Panel */}
      <div className="md:w-1/2 p-8 md:p-12 lg:p-16 bg-gradient-to-br from-orange-50 via-zinc-100 to-red-50 border-b md:border-b-0 md:border-r border-zinc-200 flex flex-col justify-between relative overflow-hidden">
        <div className='absolute inset-0 bg-[url("/pattern.svg")]'></div>
        <div className="relative z-10 flex items-center gap-3">
          <img src="/logo.svg" alt="Drivea Logo" className="max-h-9" />
          <span className="text-4xl font-medium uppercase text-zinc-900">Drivea</span>
        </div>

        <div className="relative z-10 my-12 space-y-6">
          <h2 className="text-3xl md:text-4xl lg:text-5xl tracking-tight text-zinc-900 leading-tight">
            Secure, Simple & Fast <br /> <span className="text-orange-600">Cloud Storage.</span>
          </h2>
          <p className="text-sm md:text-base text-zinc-600 max-w-md leading-relaxed">
            Store your files securely in our drive, organize into folders, share with permissions and access anywhere.
          </p>
        </div>

        <div className="relative z-10 text-sm text-zinc-500">© 2026 GreatStack. All rights reserved.</div>
      </div>

      {/* Right Auth Form */}
      <div className="md:w-1/2 p-8 md:p-12 lg:p-16 flex items-center justify-center bg-white">
        <div className="w-full max-w-md space-y-6 animate-fade-in">
          <div>
            <h3 className="text-2xl font-medium text-zinc-900">{isRegister ? 'Create an account' : 'Welcome back'}</h3>
            <p className="text-sm text-zinc-500 mt-1">
              {isRegister
                ? 'Enter your details below to get started with 1 GB free storage'
                : 'Enter your credentials to access your Drive'}
            </p>
          </div>

          <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
            {isRegister && (
              <Input
                label="Full Name"
                icon={UserIcon}
                placeholder="John Doe"
                {...registerField('name')}
                error={errors.name?.message as string}
              />
            )}

            <Input
              label="Email Address"
              type="email"
              icon={MailIcon}
              placeholder="you@example.com"
              {...registerField('email')}
              error={errors.email?.message as string}
            />

            <Input
              label="Password"
              type="password"
              icon={LockIcon}
              placeholder="••••••••"
              {...registerField('password')}
              error={errors.password?.message as string}
            />

            <Button type="submit" variant="primary" className="w-full py-3" isLoading={isLoading}>
              <span className="font-medium text-base">
                {isRegister ? 'Register Account' : 'Sign In'}
              </span>
            </Button>
          </form>

          <div className="text-center pt-2">
            {isRegister ? (
              <p className="text-xs text-zinc-500">
                Already have an account?{' '}
                <Link href="/login" className="text-orange-600 font-semibold hover:underline">
                  Sign in here
                </Link>
              </p>
            ) : (
              <p className="text-xs text-zinc-500">
                Don't have an account yet?{' '}
                <Link href="/register" className="text-orange-600 font-semibold hover:underline">
                  Create account
                </Link>
              </p>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
