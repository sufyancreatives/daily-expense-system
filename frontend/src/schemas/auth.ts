import { z } from 'zod'

const email = z.string().trim().min(1, 'Email is required.').email('Enter a valid email address.')

export const loginSchema = z.object({
  email,
  password: z.string().min(1, 'Password is required.'),
  remember_me: z.boolean().optional(),
})
export type LoginValues = z.infer<typeof loginSchema>

export const strongPassword = z
  .string()
  .min(8, 'Password must be at least 8 characters.')
  .regex(/[A-Z]/, 'Include at least one uppercase letter.')
  .regex(/[a-z]/, 'Include at least one lowercase letter.')
  .regex(/\d/, 'Include at least one number.')
  .regex(/[^A-Za-z0-9]/, 'Include at least one symbol.')

export const registerSchema = z
  .object({
    full_name: z.string().trim().min(2, 'Enter your full name (at least 2 characters).').max(120, 'Name is too long.'),
    email,
    password: strongPassword,
    confirm_password: z.string().min(1, 'Confirm your password.'),
    accept_terms: z.boolean().refine((v) => v === true, 'Please accept the Terms and Privacy Policy.'),
  })
  .refine((data) => data.password === data.confirm_password, {
    message: 'Passwords do not match.',
    path: ['confirm_password'],
  })
export type RegisterValues = z.infer<typeof registerSchema>

export const forgotPasswordSchema = z.object({ email })
export type ForgotPasswordValues = z.infer<typeof forgotPasswordSchema>

export const resetPasswordSchema = z
  .object({
    new_password: strongPassword,
    confirm_password: z.string().min(1, 'Confirm your new password.'),
  })
  .refine((data) => data.new_password === data.confirm_password, {
    message: 'Passwords do not match.',
    path: ['confirm_password'],
  })
export type ResetPasswordValues = z.infer<typeof resetPasswordSchema>

export const changePasswordSchema = z
  .object({
    current_password: z.string().min(1, 'Enter your current password.'),
    new_password: strongPassword,
    confirm_password: z.string().min(1, 'Confirm your new password.'),
  })
  .refine((data) => data.new_password === data.confirm_password, {
    message: 'Passwords do not match.',
    path: ['confirm_password'],
  })
export type ChangePasswordValues = z.infer<typeof changePasswordSchema>
