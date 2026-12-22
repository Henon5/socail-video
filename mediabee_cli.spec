# -*- mode: python ; coding: utf-8 -*-

block_cipher = None

a = Analysis(
    ['src/run_pipeline.py'],
    pathex=['.'],
    binaries=[],
    datas=[
        ('config/profiles.yaml', 'config'),
        ('config/captions.yaml', 'config'),
        ('config/fonts', 'config/fonts'),
        ('config/logo.png', 'config'),
        ('vendor/ffmpeg/ffmpeg.exe', 'vendor/ffmpeg'),
        ('vendor/ffmpeg/ffprobe.exe', 'vendor/ffmpeg'),
    ],
    hiddenimports=[
        'src', 'src.paths', 'src.config', 'src.db',
        'src.ingest', 'src.ingest.watcher', 'src.ingest.hasher',
        'src.process', 'src.process.ffmpeg', 'src.process.overlay',
        'src.process.pipeline', 'src.process.profiles',
        'src.publish', 'src.publish.base', 'src.publish.facebook',
        'src.publish.tiktok', 'src.publish.factory',
        'src.scheduler', 'src.scheduler.state', 'src.scheduler.retry',
        'src.scheduler.queue',
    ],
    hookspath=[], hooksconfig={}, runtime_hooks=[],
    excludes=['pytest', 'unittest'],
    win_no_prefer_redirects=False, win_private_assemblies=False,
    cipher=block_cipher, noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name='MediaBee-CLI',
    debug=False, bootloader_ignore_signals=False, strip=False,
    upx=False,
    console=True,        # CLI — keeps stdout attached to the terminal
)

coll = COLLECT(
    exe, a.binaries, a.zipfiles, a.datas,
    strip=False, upx=False, upx_exclude=[],
    name='MediaBee-CLI',
)
