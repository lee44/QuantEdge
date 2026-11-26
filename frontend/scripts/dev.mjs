import { existsSync } from 'node:fs'
import { join } from 'node:path'
import { spawn } from 'node:child_process'

const url = 'http://localhost:3000'
const nextCli = join(process.cwd(), 'node_modules', 'next', 'dist', 'bin', 'next')

const next = spawn(process.execPath, [nextCli, 'dev', '--hostname', '0.0.0.0'], {
  stdio: 'inherit',
  env: process.env,
})

next.on('exit', (code, signal) => {
  if (signal) {
    process.kill(process.pid, signal)
  } else {
    process.exit(code ?? 1)
  }
})

async function waitForServer() {
  while (next.exitCode === null) {
    try {
      const response = await fetch(url)
      if (response.ok) return true
    } catch {
      // The development server is still starting.
    }

    await new Promise((resolve) => setTimeout(resolve, 500))
  }

  return false
}

function openChrome() {
  if (process.platform === 'win32') {
    const candidates = [
      process.env.LOCALAPPDATA && join(process.env.LOCALAPPDATA, 'Google', 'Chrome', 'Application', 'chrome.exe'),
      process.env.PROGRAMFILES && join(process.env.PROGRAMFILES, 'Google', 'Chrome', 'Application', 'chrome.exe'),
      process.env['PROGRAMFILES(X86)'] && join(process.env['PROGRAMFILES(X86)'], 'Google', 'Chrome', 'Application', 'chrome.exe'),
    ].filter(Boolean)
    const chrome = candidates.find((candidate) => existsSync(candidate))

    if (chrome) {
      spawn(chrome, [url], { detached: true, stdio: 'ignore' }).unref()
      return
    }

    spawn(process.env.ComSpec ?? 'cmd.exe', ['/d', '/s', '/c', `start "" chrome "${url}"`], {
      detached: true,
      stdio: 'ignore',
    }).unref()
    return
  }

  const command = process.platform === 'darwin' ? 'open' : 'google-chrome'
  const args = process.platform === 'darwin' ? ['-a', 'Google Chrome', url] : [url]
  spawn(command, args, { detached: true, stdio: 'ignore' }).unref()
}

if (await waitForServer()) {
  openChrome()
}
