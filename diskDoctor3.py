#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Диск-Доктор-Диагностик (Disk Doctor Diagnostic)
Профессиональный инструмент для анализа и восстановления дисков
"""

import sys
import os
import subprocess
import re
from pathlib import Path
from datetime import datetime
from PyQt5.QtWidgets import (QApplication, QMainWindow, QTabWidget, QWidget,
                             QVBoxLayout, QHBoxLayout, QPushButton, QLabel,
                             QTextEdit, QComboBox, QProgressBar, QGroupBox,
                             QMessageBox, QFileDialog, QCheckBox, QSplitter,
                             QTreeWidget, QTreeWidgetItem, QHeaderView, QLineEdit)
from PyQt5.QtCore import Qt, QThread, pyqtSignal, QTimer
from PyQt5.QtGui import QFont, QColor, QIcon
import psutil


class InstallThread(QThread):
    """Поток для установки зависимостей"""
    progress = pyqtSignal(str)
    finished = pyqtSignal(bool)
    error = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.packages = [
            'smartmontools',      # SMART анализ
            'badblocks',          # Поиск битых секторов (в e2fsprogs)
            'gparted',            # Управление разделами
            'testdisk',           # Восстановление разделов
            'photorec',           # Восстановление файлов (в testdisk)
            'gddrescue',          # Копирование с битых дисков
            'ddrescueview',       # Визуализация ddrescue
            'exfatprogs',         # Поддержка exFAT
            'ntfs-3g',            # Поддержка NTFS
            'hfsprogs',           # Поддержка HFS+
            'btrfs-progs',        # Поддержка Btrfs
            'xfsprogs',           # Поддержка XFS
            'f2fs-tools',         # Поддержка F2FS
            'udisks2',            # Службы монтирования
            'gvfs',               # Виртуальные файловые системы
            'gvfs-backends',      # Бэкенды GVFS
            'hdparm',             # Информация о дисках
            'parted',             # Управление разделами (CLI)
            'dosfstools',         # FAT32 утилиты
            'e2fsprogs',          # ext2/3/4 утилиты
            'pyqt5-dev-tools'     # PyQt5 инструменты
        ]

    def run(self):
        try:
            self.progress.emit("Обновление списка пакетов...")
            result = subprocess.run(
                "sudo apt update",
                shell=True, capture_output=True, text=True
            )
            
            if result.returncode != 0:
                self.error.emit(f"Ошибка обновления: {result.stderr}")
                return

            self.progress.emit(f"Установка {len(self.packages)} пакетов...")
            
            # Устанавливаем все пакеты одной командой
            packages_str = ' '.join(self.packages)
            cmd = f"sudo apt install -y {packages_str}"
            
            process = subprocess.Popen(
                cmd, shell=True, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, text=True
            )
            
            # Читаем вывод
            for line in process.stdout:
                self.progress.emit(line.strip())
            
            process.wait()
            
            if process.returncode == 0:
                self.progress.emit("✅ Все пакеты установлены успешно!")
                self.finished.emit(True)
            else:
                error_output = process.stderr.read()
                self.error.emit(f"Ошибка установки: {error_output}")
                self.finished.emit(False)
                
        except Exception as e:
            self.error.emit(str(e))
            self.finished.emit(False)


class CheckDependenciesThread(QThread):
    """Поток для проверки установленных зависимостей"""
    finished = pyqtSignal(dict)

    def __init__(self):
        super().__init__()
        self.packages = [
            'smartmontools', 'gparted', 'testdisk', 'gddrescue',
            'exfatprogs', 'ntfs-3g', 'hdparm', 'parted'
        ]

    def run(self):
        result = {}
        for package in self.packages:
            check = subprocess.run(
                f"dpkg -l | grep -q {package}",
                shell=True
            )
            result[package] = check.returncode == 0
        
        self.finished.emit(result)


class DiskScanner(QThread):
    """Поток для сканирования диска"""
    progress = pyqtSignal(int, str)
    finished = pyqtSignal(dict)
    error = pyqtSignal(str)

    def __init__(self, device_path):
        super().__init__()
        self.device_path = device_path

    def run(self):
        try:
            result = {
                'device': self.device_path,
                'smart': {},
                'partitions': [],
                'filesystem': {},
                'bad_blocks': 0,
                'health': 'unknown'
            }

            # SMART анализ
            self.progress.emit(10, "Анализ SMART...")
            smart_data = self.run_smartctl()
            result['smart'] = smart_data

            # Разделы
            self.progress.emit(30, "Анализ разделов...")
            partitions = self.run_lsblk()
            result['partitions'] = partitions

            # Проверка файловой системы
            self.progress.emit(50, "Проверка файловой системы...")
            fs_check = self.run_fsck()
            result['filesystem'] = fs_check

            # Битые блоки
            self.progress.emit(70, "Поиск битых секторов...")
            bad_blocks = self.run_badblocks()
            result['bad_blocks'] = bad_blocks

            # Определение здоровья
            result['health'] = self.calculate_health(result)

            self.progress.emit(100, "Завершено")
            self.finished.emit(result)

        except Exception as e:
            self.error.emit(str(e))

    def run_command(self, cmd, timeout=60):
        """Выполнение команды с таймаутом"""
        try:
            result = subprocess.run(
                cmd, shell=True, capture_output=True,
                text=True, timeout=timeout
            )
            return result.stdout + result.stderr
        except subprocess.TimeoutExpired:
            return "Таймаут выполнения команды"
        except Exception as e:
            return f"Ошибка: {e}"

    def run_smartctl(self):
        """SMART анализ"""
        output = self.run_command(f"sudo smartctl -a {self.device_path}")
        smart_data = {}

        # Парсинг SMART атрибутов
        for line in output.split('\n'):
            if 'Reallocated_Sector_Ct' in line:
                smart_data['reallocated'] = int(line.split()[9]) if len(line.split()) > 9 else 0
            elif 'Current_Pending_Sector' in line:
                smart_data['pending'] = int(line.split()[9]) if len(line.split()) > 9 else 0
            elif 'Offline_Uncorrectable' in line:
                smart_data['uncorrectable'] = int(line.split()[9]) if len(line.split()) > 9 else 0
            elif 'Temperature_Celsius' in line:
                smart_data['temperature'] = int(line.split()[9]) if len(line.split()) > 9 else 0

        return smart_data

    def run_lsblk(self):
        """Анализ разделов"""
        output = self.run_command(f"lsblk -f {self.device_path}")
        partitions = []

        for line in output.split('\n'):
            if self.device_path in line and 'part' in line:
                parts = line.split()
                if len(parts) >= 7:
                    partitions.append({
                        'name': parts[0],
                        'fstype': parts[1] if len(parts) > 1 else 'unknown',
                        'label': parts[2] if len(parts) > 2 else '',
                        'uuid': parts[3] if len(parts) > 3 else '',
                        'mountpoint': parts[6] if len(parts) > 6 else ''
                    })

        return partitions

    def run_fsck(self):
        """Проверка файловой системы"""
        output = self.run_command(f"sudo fsck.fat -v {self.device_path}1 2>&1 || echo 'fsck failed'")
        return {'output': output, 'errors': 'error' in output.lower()}

    def run_badblocks(self):
        """Поиск битых блоков"""
        output = self.run_command(f"sudo badblocks -v {self.device_path} 2>&1 | tail -1")
        match = re.search(r'(\d+) bad blocks', output)
        return int(match.group(1)) if match else 0

    def calculate_health(self, result):
        """Расчет состояния здоровья диска"""
        smart = result.get('smart', {})
        bad_blocks = result.get('bad_blocks', 0)
        fs_errors = result.get('filesystem', {}).get('errors', False)

        if bad_blocks > 100 or smart.get('reallocated', 0) > 100:
            return 'critical'
        elif bad_blocks > 10 or smart.get('pending', 0) > 10 or fs_errors:
            return 'warning'
        elif bad_blocks > 0 or smart.get('reallocated', 0) > 0:
            return 'caution'
        else:
            return 'healthy'


class DiskBackupThread(QThread):
    """Поток для создания резервной копии диска"""
    progress = pyqtSignal(int, str)
    finished = pyqtSignal(bool, str)
    error = pyqtSignal(str)

    def __init__(self, source_device, dest_path, image_name):
        super().__init__()
        self.source_device = source_device
        self.dest_path = dest_path
        self.image_name = image_name
        self.process = None

    def run(self):
        try:
            full_path = os.path.join(self.dest_path, self.image_name)
            
            # Получаем размер диска для прогресса
            size_output = subprocess.run(
                f"sudo blockdev --getsize64 {self.source_device}",
                shell=True, capture_output=True, text=True
            )
            total_size = int(size_output.stdout.strip())
            
            self.progress.emit(0, f"Создание образа {self.image_name}...")
            
            # Запускаем dd с прогрессом
            cmd = f"sudo dd if={self.source_device} of={full_path} bs=4M status=progress"
            self.process = subprocess.Popen(
                cmd, shell=True, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, text=True
            )
            
            # Читаем вывод для прогресса
            copied_bytes = 0
            while True:
                line = self.process.stderr.readline()
                if not line and self.process.poll() is not None:
                    break
                
                # Парсим строку прогресса dd
                match = re.search(r'(\d+) bytes', line)
                if match:
                    copied_bytes = int(match.group(1))
                    percent = int((copied_bytes / total_size) * 100)
                    self.progress.emit(percent, f"Скопировано: {copied_bytes / (1024**3):.2f} GB")
            
            self.process.wait()
            
            if self.process.returncode == 0:
                self.progress.emit(100, "Образ создан успешно!")
                self.finished.emit(True, full_path)
            else:
                self.error.emit(f"Ошибка создания образа: {self.process.stderr.read()}")
                
        except Exception as e:
            self.error.emit(str(e))


class DiskRestoreThread(QThread):
    """Поток для восстановления диска из образа"""
    progress = pyqtSignal(int, str)
    finished = pyqtSignal(bool, str)
    error = pyqtSignal(str)

    def __init__(self, image_path, target_device):
        super().__init__()
        self.image_path = image_path
        self.target_device = target_device
        self.process = None

    def run(self):
        try:
            # Получаем размер образа
            image_size = os.path.getsize(self.image_path)
            
            self.progress.emit(0, f"Восстановление {self.target_device} из образа...")
            
            # Запускаем dd с прогрессом
            cmd = f"sudo dd if={self.image_path} of={self.target_device} bs=4M status=progress"
            self.process = subprocess.Popen(
                cmd, shell=True, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, text=True
            )
            
            # Читаем вывод для прогресса
            copied_bytes = 0
            while True:
                line = self.process.stderr.readline()
                if not line and self.process.poll() is not None:
                    break
                
                # Парсим строку прогресса dd
                match = re.search(r'(\d+) bytes', line)
                if match:
                    copied_bytes = int(match.group(1))
                    percent = int((copied_bytes / image_size) * 100)
                    self.progress.emit(percent, f"Восстановлено: {copied_bytes / (1024**3):.2f} GB")
            
            self.process.wait()
            
            if self.process.returncode == 0:
                self.progress.emit(100, "Восстановление завершено успешно!")
                self.finished.emit(True, self.target_device)
            else:
                self.error.emit(f"Ошибка восстановления: {self.process.stderr.read()}")
                
        except Exception as e:
            self.error.emit(str(e))


class DiskDoctorApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.init_ui()
        self.load_disks()
        self.check_dependencies()

    def init_ui(self):
        """Инициализация интерфейса"""
        self.setWindowTitle("Диск-Доктор-Диагностик v1.2")
        self.setGeometry(100, 100, 1200, 800)

        # Центральное окно
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QVBoxLayout(central_widget)

        # Вкладки
        self.tabs = QTabWidget()
        main_layout.addWidget(self.tabs)

        # Вкладка 0: Резервное копирование
        self.tab_backup = self.create_backup_tab()
        self.tabs.addTab(self.tab_backup, "💾 Резервное копирование")

        # Вкладка 1: Все диски
        self.tab_all_disks = self.create_all_disks_tab()
        self.tabs.addTab(self.tab_all_disks, "📊 Все диски")

        # Вкладка 2: Флешки/SD карты
        self.tab_flash = self.create_flash_tab()
        self.tabs.addTab(self.tab_flash, "💾 Флешки/SD")

        # Вкладка 3: Диск на выбор
        self.tab_custom = self.create_custom_disk_tab()
        self.tabs.addTab(self.tab_custom, "🔍 Диск на выбор")

        # Вкладка 4: Восстановление
        self.tab_recovery = self.create_recovery_tab()
        self.tabs.addTab(self.tab_recovery, "🔧 Восстановление")

        # Вкладка 5: Разделы
        self.tab_partitions = self.create_partitions_tab()
        self.tabs.addTab(self.tab_partitions, "⚙️ Разделы")

        # Статус бар
        self.statusBar().showMessage("Готов к работе")

    def create_backup_tab(self):
        """Вкладка резервного копирования"""
        widget = QWidget()
        layout = QVBoxLayout(widget)

        # === УСТАНОВКА ЗАВИСИМОСТЕЙ (НОВОЕ!) ===
        deps_group = QGroupBox("📦 Установка зависимостей")
        deps_layout = QVBoxLayout()

        deps_info = QLabel(
            "Для работы программы необходимо установить следующие утилиты:\n"
            "smartmontools, gparted, testdisk, gddrescue, exfatprogs, ntfs-3g и др."
        )
        deps_info.setWordWrap(True)
        deps_layout.addWidget(deps_info)

        btn_install = QPushButton("📥 Установить все зависимости")
        btn_install.setStyleSheet("background-color: #2196F3; color: white; font-weight: bold; padding: 10px;")
        btn_install.clicked.connect(self.install_dependencies)
        deps_layout.addWidget(btn_install)

        self.install_progress = QProgressBar()
        self.install_progress.setVisible(False)
        deps_layout.addWidget(self.install_progress)

        self.install_log = QTextEdit()
        self.install_log.setReadOnly(True)
        self.install_log.setMaximumHeight(100)
        self.install_log.setVisible(False)
        deps_layout.addWidget(self.install_log)

        deps_group.setLayout(deps_layout)
        layout.addWidget(deps_group)

        # === СОЗДАНИЕ ОБРАЗА ===
        backup_group = QGroupBox("📀 Создание резервной копии")
        backup_layout = QVBoxLayout()

        # Выбор диска
        disk_layout = QHBoxLayout()
        disk_layout.addWidget(QLabel("Диск-источник:"))
        self.backup_source = QComboBox()
        self.backup_source.setMinimumWidth(300)
        disk_layout.addWidget(self.backup_source)
        btn_refresh_source = QPushButton("🔄")
        btn_refresh_source.clicked.connect(self.refresh_backup_disks)
        disk_layout.addWidget(btn_refresh_source)
        backup_layout.addLayout(disk_layout)

        # Выбор папки
        dest_layout = QHBoxLayout()
        dest_layout.addWidget(QLabel("Папка назначения:"))
        self.backup_dest = QLineEdit()
        self.backup_dest.setPlaceholderText("/home/user/backups")
        dest_layout.addWidget(self.backup_dest)
        btn_browse_dest = QPushButton("📁 Обзор")
        btn_browse_dest.clicked.connect(self.browse_backup_dest)
        dest_layout.addWidget(btn_browse_dest)
        backup_layout.addLayout(dest_layout)

        # Имя образа
        name_layout = QHBoxLayout()
        name_layout.addWidget(QLabel("Имя образа:"))
        self.backup_name = QLineEdit()
        self.backup_name.setPlaceholderText("автоматически: sda_2024-01-15_14-30-00.img")
        name_layout.addWidget(self.backup_name)
        btn_auto_name = QPushButton("🔄 Авто")
        btn_auto_name.clicked.connect(self.generate_backup_name)
        name_layout.addWidget(btn_auto_name)
        backup_layout.addLayout(name_layout)

        # Кнопка создания
        btn_create_backup = QPushButton("💾 Создать резервную копию")
        btn_create_backup.setStyleSheet("background-color: #4CAF50; color: white; font-weight: bold; padding: 10px;")
        btn_create_backup.clicked.connect(self.create_backup)
        backup_layout.addWidget(btn_create_backup)

        # Прогресс
        self.backup_progress = QProgressBar()
        backup_layout.addWidget(self.backup_progress)

        # Лог
        self.backup_log = QTextEdit()
        self.backup_log.setReadOnly(True)
        self.backup_log.setMaximumHeight(150)
        backup_layout.addWidget(self.backup_log)

        backup_group.setLayout(backup_layout)
        layout.addWidget(backup_group)

        # === ВОССТАНОВЛЕНИЕ ИЗ ОБРАЗА ===
        restore_group = QGroupBox("🔄 Восстановление из образа")
        restore_layout = QVBoxLayout()

        # Выбор целевого диска
        target_layout = QHBoxLayout()
        target_layout.addWidget(QLabel("Целевой диск:"))
        self.restore_target = QComboBox()
        self.restore_target.setMinimumWidth(300)
        target_layout.addWidget(self.restore_target)
        btn_refresh_target = QPushButton("🔄")
        btn_refresh_target.clicked.connect(self.refresh_restore_disks)
        target_layout.addWidget(btn_refresh_target)
        restore_layout.addLayout(target_layout)

        # Выбор образа
        image_layout = QHBoxLayout()
        image_layout.addWidget(QLabel("Образ для восстановления:"))
        self.restore_image = QLineEdit()
        self.restore_image.setPlaceholderText("/path/to/backup.img")
        image_layout.addWidget(self.restore_image)
        btn_browse_image = QPushButton("📁 Обзор")
        btn_browse_image.clicked.connect(self.browse_restore_image)
        image_layout.addWidget(btn_browse_image)
        restore_layout.addLayout(image_layout)

        # Кнопка восстановления
        btn_restore = QPushButton("🔄 Восстановить из образа")
        btn_restore.setStyleSheet("background-color: #ff9800; color: white; font-weight: bold; padding: 10px;")
        btn_restore.clicked.connect(self.restore_from_image)
        restore_layout.addWidget(btn_restore)

        # Прогресс
        self.restore_progress = QProgressBar()
        restore_layout.addWidget(self.restore_progress)

        # Лог
        self.restore_log = QTextEdit()
        self.restore_log.setReadOnly(True)
        self.restore_log.setMaximumHeight(150)
        restore_layout.addWidget(self.restore_log)

        restore_group.setLayout(restore_layout)
        layout.addWidget(restore_group)

        return widget

    def install_dependencies(self):
        """Установка всех зависимостей"""
        reply = QMessageBox.question(
            self, "Установка зависимостей",
            "Будут установлены следующие пакеты:\n"
            "smartmontools, gparted, testdisk, gddrescue, exfatprogs,\n"
            "ntfs-3g, hfsprogs, btrfs-progs, xfsprogs, f2fs-tools и др.\n\n"
            "Продолжить?",
            QMessageBox.Yes | QMessageBox.No
        )

        if reply == QMessageBox.Yes:
            self.install_progress.setVisible(True)
            self.install_progress.setValue(0)
            self.install_log.setVisible(True)
            self.install_log.clear()
            self.install_log.append("Начало установки зависимостей...\n")

            self.install_thread = InstallThread()
            self.install_thread.progress.connect(self.update_install_progress)
            self.install_thread.finished.connect(self.install_finished)
            self.install_thread.error.connect(self.install_error)
            self.install_thread.start()

    def update_install_progress(self, message):
        """Обновление прогресса установки"""
        self.install_log.append(message)
        self.statusBar().showMessage(message)

    def install_finished(self, success):
        """Завершение установки"""
        if success:
            self.install_log.append("\n✅ Все зависимости установлены успешно!")
            self.install_progress.setValue(100)
            QMessageBox.information(self, "Успех", "Все зависимости установлены!\nПерезапустите программу для применения изменений.")
        else:
            self.install_log.append("\n❌ Ошибка установки")
            self.install_progress.setValue(0)

    def install_error(self, error):
        """Ошибка установки"""
        self.install_log.append(f"\n❌ Ошибка: {error}")
        QMessageBox.critical(self, "Ошибка", error)

    def check_dependencies(self):
        """Проверка установленных зависимостей"""
        self.check_thread = CheckDependenciesThread()
        self.check_thread.finished.connect(self.show_dependencies_status)
        self.check_thread.start()

    def show_dependencies_status(self, result):
        """Показ статуса зависимостей"""
        missing = [pkg for pkg, installed in result.items() if not installed]
        
        if missing:
            self.statusBar().showMessage(
                f"⚠️ Отсутствуют пакеты: {', '.join(missing)}. Нажмите 'Установить все зависимости'."
            )
        else:
            self.statusBar().showMessage("✅ Все зависимости установлены")

    # ... остальные методы остаются без изменений ...

    def create_all_disks_tab(self):
        """Вкладка анализа всех дисков"""
        widget = QWidget()
        layout = QVBoxLayout(widget)

        # Кнопка сканирования
        btn_scan = QPushButton("🔍 Сканировать все диски")
        btn_scan.clicked.connect(self.scan_all_disks)
        layout.addWidget(btn_scan)

        # Дерево дисков
        self.disk_tree = QTreeWidget()
        self.disk_tree.setHeaderLabels(["Устройство", "Размер", "Тип", "Состояние", "Температура"])
        self.disk_tree.header().setSectionResizeMode(QHeaderView.Stretch)
        layout.addWidget(self.disk_tree)

        # Лог
        self.log_all = QTextEdit()
        self.log_all.setReadOnly(True)
        layout.addWidget(self.log_all)

        return widget

    def create_flash_tab(self):
        """Вкладка флешек и SD карт"""
        widget = QWidget()
        layout = QVBoxLayout(widget)

        # Выбор устройства
        flash_layout = QHBoxLayout()
        flash_layout.addWidget(QLabel("Выберите устройство:"))
        self.flash_combo = QComboBox()
        flash_layout.addWidget(self.flash_combo)
        btn_refresh = QPushButton("🔄 Обновить")
        btn_refresh.clicked.connect(self.load_flash_drives)
        flash_layout.addWidget(btn_refresh)
        layout.addLayout(flash_layout)

        # Кнопки действий
        btn_layout = QHBoxLayout()
        btn_scan_flash = QPushButton("🔍 Анализ")
        btn_scan_flash.clicked.connect(self.scan_flash)
        btn_layout.addWidget(btn_scan_flash)

        btn_read = QPushButton("📖 Читать диск")
        btn_read.clicked.connect(self.read_flash)
        btn_layout.addWidget(btn_read)

        btn_copy = QPushButton("📋 Копировать для анализа")
        btn_copy.clicked.connect(self.copy_flash)
        btn_layout.addWidget(btn_copy)

        btn_repair = QPushButton("🔧 Лечить диск")
        btn_repair.clicked.connect(self.repair_flash)
        btn_layout.addWidget(btn_repair)

        layout.addLayout(btn_layout)

        # Прогресс бар
        self.flash_progress = QProgressBar()
        layout.addWidget(self.flash_progress)

        # Результат
        self.flash_result = QTextEdit()
        self.flash_result.setReadOnly(True)
        layout.addWidget(self.flash_result)

        return widget

    def create_custom_disk_tab(self):
        """Вкладка диска на выбор"""
        widget = QWidget()
        layout = QVBoxLayout(widget)

        # Выбор устройства
        custom_layout = QHBoxLayout()
        custom_layout.addWidget(QLabel("Путь к устройству:"))
        self.custom_path = QComboBox()
        self.custom_path.setEditable(True)
        custom_layout.addWidget(self.custom_path)
        layout.addLayout(custom_layout)

        # Кнопки
        btn_layout = QHBoxLayout()
        btn_scan = QPushButton("🔍 Сканировать")
        btn_scan.clicked.connect(self.scan_custom_disk)
        btn_layout.addWidget(btn_scan)

        btn_mount = QPushButton("📂 Смонтировать")
        btn_mount.clicked.connect(self.mount_disk)
        btn_layout.addWidget(btn_mount)

        btn_unmount = QPushButton("⏏️ Размонтировать")
        btn_unmount.clicked.connect(self.unmount_disk)
        btn_layout.addWidget(btn_unmount)

        layout.addLayout(btn_layout)

        # Информация о диске
        self.disk_info = QTextEdit()
        self.disk_info.setReadOnly(True)
        layout.addWidget(self.disk_info)

        return widget

    def create_recovery_tab(self):
        """Вкладка восстановления"""
        widget = QWidget()
        layout = QVBoxLayout(widget)

        # Выбор образа
        img_layout = QHBoxLayout()
        img_layout.addWidget(QLabel("Образ для анализа:"))
        self.image_path = QComboBox()
        self.image_path.setEditable(True)
        img_layout.addWidget(self.image_path)
        btn_browse = QPushButton("📁 Обзор")
        btn_browse.clicked.connect(self.browse_image)
        img_layout.addWidget(btn_browse)
        layout.addLayout(img_layout)

        # Кнопки восстановления
        btn_layout = QHBoxLayout()
        btn_analyze = QPushButton("🔍 Анализ образа")
        btn_analyze.clicked.connect(self.analyze_image)
        btn_layout.addWidget(btn_analyze)

        btn_recover = QPushButton("🔧 Восстановить файлы")
        btn_recover.clicked.connect(self.recover_files)
        btn_layout.addWidget(btn_recover)

        layout.addLayout(btn_layout)

        # Результат
        self.recovery_log = QTextEdit()
        self.recovery_log.setReadOnly(True)
        layout.addWidget(self.recovery_log)

        return widget

    def create_partitions_tab(self):
        """Вкладка работы с разделами"""
        widget = QWidget()
        layout = QVBoxLayout(widget)

        # Предупреждение
        warning = QLabel("⚠️ ВНИМАНИЕ: GParted может уничтожить данные всех дисков при неправильном обращении!")
        warning.setStyleSheet("color: red; font-weight: bold; font-size: 14px;")
        layout.addWidget(warning)

        # Ссылка на инструкцию
        link_label = QLabel('📖 <a href="https://github.com/your-repo/disk-doctor/wiki/GParted-Guide">Инструкция по использованию GParted</a>')
        link_label.setOpenExternalLinks(True)
        layout.addWidget(link_label)

        # Кнопка запуска GParted
        btn_gparted = QPushButton("🚀 Запустить GParted")
        btn_gparted.clicked.connect(self.launch_gparted)
        btn_gparted.setStyleSheet("background-color: #ff4444; color: white; font-weight: bold; padding: 10px;")
        layout.addWidget(btn_gparted)

        # Лог
        self.partition_log = QTextEdit()
        self.partition_log.setReadOnly(True)
        layout.addWidget(self.partition_log)

        return widget

    def load_disks(self):
        """Загрузка списка дисков"""
        self.disk_tree.clear()
        self.flash_combo.clear()
        self.custom_path.clear()
        self.backup_source.clear()
        self.restore_target.clear()

        disks = psutil.disk_partitions(all=True)
        for disk in disks:
            try:
                usage = psutil.disk_usage(disk.mountpoint)
                size_gb = usage.total / (1024**3)
                item = QTreeWidgetItem([
                    disk.device,
                    f"{size_gb:.1f} GB",
                    disk.fstype,
                    "✅ OK",
                    "N/A"
                ])
                self.disk_tree.addTopLevelItem(item)

                # Добавляем в комбо-боксы
                if 'sd' in disk.device or 'mmc' in disk.device:
                    self.flash_combo.addItem(disk.device)
                self.custom_path.addItem(disk.device)
                self.backup_source.addItem(disk.device)
                self.restore_target.addItem(disk.device)

            except PermissionError:
                pass

    def refresh_backup_disks(self):
        """Обновление списка дисков для резервного копирования"""
        self.backup_source.clear()
        output = subprocess.run("lsblk -d -o NAME,SIZE,MODEL | grep -E 'sd|mmc|nvme'",
                                shell=True, capture_output=True, text=True)
        for line in output.stdout.strip().split('\n'):
            if line:
                parts = line.split()
                if parts:
                    self.backup_source.addItem(f"/dev/{parts[0]}")

    def refresh_restore_disks(self):
        """Обновление списка дисков для восстановления"""
        self.restore_target.clear()
        output = subprocess.run("lsblk -d -o NAME,SIZE,MODEL | grep -E 'sd|mmc|nvme'",
                                shell=True, capture_output=True, text=True)
        for line in output.stdout.strip().split('\n'):
            if line:
                parts = line.split()
                if parts:
                    self.restore_target.addItem(f"/dev/{parts[0]}")

    def browse_backup_dest(self):
        """Выбор папки для резервной копии"""
        folder = QFileDialog.getExistingDirectory(self, "Выберите папку для сохранения")
        if folder:
            self.backup_dest.setText(folder)

    def generate_backup_name(self):
        """Генерация имени образа"""
        device = self.backup_source.currentText()
        if not device:
            return

        # Извлекаем имя устройства (sda, sdb, mmcblk0)
        device_name = os.path.basename(device)
        
        # Текущая дата и время
        timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        
        # Формируем имя
        image_name = f"{device_name}_{timestamp}.img"
        self.backup_name.setText(image_name)

    def create_backup(self):
        """Создание резервной копии"""
        device = self.backup_source.currentText()
        dest = self.backup_dest.text()
        name = self.backup_name.text()

        if not device or not dest or not name:
            QMessageBox.warning(self, "Ошибка", "Заполните все поля")
            return

        if not os.path.exists(dest):
            QMessageBox.warning(self, "Ошибка", f"Папка {dest} не существует")
            return

        # Подтверждение
        reply = QMessageBox.question(
            self, "Подтверждение",
            f"Создать резервную копию {device}?\n"
            f"Образ: {name}\n"
            f"Папка: {dest}\n\n"
            "Это может занять много времени!",
            QMessageBox.Yes | QMessageBox.No
        )

        if reply == QMessageBox.Yes:
            self.backup_log.clear()
            self.backup_log.append(f"Начало создания резервной копии...")
            self.backup_log.append(f"Источник: {device}")
            self.backup_log.append(f"Назначение: {os.path.join(dest, name)}")
            self.backup_log.append("")

            self.backup_progress.setValue(0)
            
            self.backup_thread = DiskBackupThread(device, dest, name)
            self.backup_thread.progress.connect(self.update_backup_progress)
            self.backup_thread.finished.connect(self.backup_finished)
            self.backup_thread.error.connect(self.backup_error)
            self.backup_thread.start()

    def update_backup_progress(self, percent, message):
        """Обновление прогресса резервного копирования"""
        self.backup_progress.setValue(percent)
        self.statusBar().showMessage(message)
        if percent % 10 == 0:  # Обновляем лог каждые 10%
            self.backup_log.append(f"[{percent}%] {message}")

    def backup_finished(self, success, path):
        """Завершение резервного копирования"""
        if success:
            self.backup_log.append(f"\n✅ Резервная копия создана: {path}")
            QMessageBox.information(self, "Успех", f"Резервная копия создана:\n{path}")
        else:
            self.backup_log.append(f"\n❌ Ошибка создания резервной копии")

    def backup_error(self, error):
        """Ошибка резервного копирования"""
        self.backup_log.append(f"\n❌ Ошибка: {error}")
        QMessageBox.critical(self, "Ошибка", error)

    def browse_restore_image(self):
        """Выбор образа для восстановления"""
        path, _ = QFileDialog.getOpenFileName(
            self, "Выберите образ для восстановления",
            "", "Images (*.img *.iso);;All Files (*)"
        )
        if path:
            self.restore_image.setText(path)
            self.check_image_device_match()

    def check_image_device_match(self):
        """Проверка соответствия образа и целевого диска"""
        image_path = self.restore_image.text()
        target_device = self.restore_target.currentText()

        if not image_path or not target_device:
            return

        # Извлекаем имя устройства из пути образа
        image_basename = os.path.basename(image_path)
        
        # Проверяем, есть ли имя устройства в имени образа
        target_name = os.path.basename(target_device)
        
        if target_name not in image_basename:
            # Предупреждение
            reply = QMessageBox.warning(
                self, "⚠️ ВНИМАНИЕ: Несоответствие образа и диска!",
                f"Имя образа: {image_basename}\n"
                f"Целевой диск: {target_device}\n\n"
                f"Имя образа НЕ содержит '{target_name}'.\n\n"
                "Подумайте еще раз - этот ли образ относится к данному диску?\n"
                "Восстановление неправильного образа может привести к потере данных!",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No
            )
            
            if reply == QMessageBox.No:
                self.restore_image.clear()

    def restore_from_image(self):
        """Восстановление из образа"""
        target = self.restore_target.currentText()
        image = self.restore_image.text()

        if not target or not image:
            QMessageBox.warning(self, "Ошибка", "Выберите целевой диск и образ")
            return

        if not os.path.exists(image):
            QMessageBox.warning(self, "Ошибка", f"Образ {image} не найден")
            return

        # Подтверждение
        reply = QMessageBox.critical(
            self, "⚠️ КРИТИЧЕСКОЕ ДЕЙСТВИЕ",
            f"Восстановление {target} из образа:\n{image}\n\n"
            "⚠️ ВСЕ ДАННЫЕ НА ДИСКЕ БУДУТ УНИЧТОЖЕНЫ!\n\n"
            "Вы уверены, что хотите продолжить?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )

        if reply == QMessageBox.Yes:
            # Размонтируем все разделы
            subprocess.run(f"sudo umount {target}* 2>/dev/null", shell=True)
            
            self.restore_log.clear()
            self.restore_log.append(f"Начало восстановления...")
            self.restore_log.append(f"Цель: {target}")
            self.restore_log.append(f"Образ: {image}")
            self.restore_log.append("")

            self.restore_progress.setValue(0)
            
            self.restore_thread = DiskRestoreThread(image, target)
            self.restore_thread.progress.connect(self.update_restore_progress)
            self.restore_thread.finished.connect(self.restore_finished)
            self.restore_thread.error.connect(self.restore_error)
            self.restore_thread.start()

    def update_restore_progress(self, percent, message):
        """Обновление прогресса восстановления"""
        self.restore_progress.setValue(percent)
        self.statusBar().showMessage(message)
        if percent % 10 == 0:
            self.restore_log.append(f"[{percent}%] {message}")

    def restore_finished(self, success, device):
        """Завершение восстановления"""
        if success:
            self.restore_log.append(f"\n✅ Восстановление завершено: {device}")
            QMessageBox.information(self, "Успех", f"Восстановление завершено:\n{device}")
        else:
            self.restore_log.append(f"\n❌ Ошибка восстановления")

    def restore_error(self, error):
        """Ошибка восстановления"""
        self.restore_log.append(f"\n❌ Ошибка: {error}")
        QMessageBox.critical(self, "Ошибка", error)

    def load_flash_drives(self):
        """Загрузка флешек и SD карт"""
        self.flash_combo.clear()
        output = subprocess.run("lsblk -d -o NAME,SIZE,MODEL | grep -E 'sd|mmc'",
                                shell=True, capture_output=True, text=True)
        for line in output.stdout.strip().split('\n'):
            if line:
                parts = line.split()
                if parts:
                    self.flash_combo.addItem(f"/dev/{parts[0]}")

    def scan_all_disks(self):
        """Сканирование всех дисков"""
        self.log_all.clear()
        self.log_all.append("Начало сканирования всех дисков...\n")

        disks = psutil.disk_partitions(all=True)
        for disk in disks:
            try:
                usage = psutil.disk_usage(disk.mountpoint)
                self.log_all.append(f"📊 {disk.device}")
                self.log_all.append(f"   Размер: {usage.total / (1024**3):.1f} GB")
                self.log_all.append(f"   Использовано: {usage.used / (1024**3):.1f} GB")
                self.log_all.append(f"   Свободно: {usage.free / (1024**3):.1f} GB")
                self.log_all.append(f"   Файловая система: {disk.fstype}")
                self.log_all.append("")
            except PermissionError:
                pass

        self.statusBar().showMessage("Сканирование завершено")

    def scan_flash(self):
        """Сканирование флешки/SD карты"""
        device = self.flash_combo.currentText()
        if not device:
            QMessageBox.warning(self, "Ошибка", "Выберите устройство")
            return

        self.flash_result.clear()
        self.flash_progress.setValue(0)

        self.scanner = DiskScanner(device)
        self.scanner.progress.connect(self.update_progress)
        self.scanner.finished.connect(self.show_scan_result)
        self.scanner.error.connect(self.show_error)
        self.scanner.start()

    def update_progress(self, value, message):
        """Обновление прогресса"""
        self.flash_progress.setValue(value)
        self.statusBar().showMessage(message)

    def show_scan_result(self, result):
        """Показ результата сканирования"""
        self.flash_result.clear()

        health_color = {
            'healthy': '🟢 Зеленый - Норма',
            'caution': '🟡 Желтый - Внимание',
            'warning': '🟠 Оранжевый - Предупреждение',
            'critical': '🔴 Красный - Критично',
            'unknown': '⚫ Черный - Системные данные (Read-Only)'
        }.get(result['health'], '⚫ Неизвестно')

        self.flash_result.append(f"=== РЕЗУЛЬТАТ АНАЛИЗА ===\n")
        self.flash_result.append(f"Устройство: {result['device']}")
        self.flash_result.append(f"Состояние: {health_color}\n")

        if result['smart']:
            self.flash_result.append("=== SMART ДАННЫЕ ===")
            self.flash_result.append(f"Переназначенные сектора: {result['smart'].get('reallocated', 0)}")
            self.flash_result.append(f"Ожидающие переназначения: {result['smart'].get('pending', 0)}")
            self.flash_result.append(f"Температура: {result['smart'].get('temperature', 'N/A')}°C\n")

        self.flash_result.append(f"Битые блоки: {result['bad_blocks']}")

        if result['partitions']:
            self.flash_result.append("\n=== РАЗДЕЛЫ ===")
            for part in result['partitions']:
                self.flash_result.append(f"  {part['name']}: {part['fstype']} - {part['mountpoint']}")

    def show_error(self, error):
        """Показ ошибки"""
        QMessageBox.critical(self, "Ошибка", error)

    def read_flash(self):
        """Чтение флешки"""
        device = self.flash_combo.currentText()
        if not device:
            return

        output = subprocess.run(f"sudo dd if={device} bs=4M count=100 status=progress",
                                shell=True, capture_output=True, text=True)
        self.flash_result.append(f"=== ЧТЕНИЕ ДИСКА ===\n{output.stdout}")

    def copy_flash(self):
        """Копирование флешки для анализа"""
        device = self.flash_combo.currentText()
        if not device:
            return

        dest_dir = QFileDialog.getExistingDirectory(self, "Выберите папку для сохранения")
        if dest_dir:
            image_path = f"{dest_dir}/disk_image.img"
            self.flash_result.append(f"Копирование {device} -> {image_path}...")
            self.flash_result.append("Используйте: sudo dd if=/dev/sda of=/path/to/image.img bs=4M status=progress")

    def repair_flash(self):
        """Лечение флешки"""
        device = self.flash_combo.currentText()
        if not device:
            return

        reply = QMessageBox.question(
            self, "Подтверждение",
            f"Вы уверены, что хотите восстановить {device}?\n"
            "Это может привести к потере данных!",
            QMessageBox.Yes | QMessageBox.No
        )

        if reply == QMessageBox.Yes:
            self.flash_result.append(f"Восстановление {device}...")
            self.flash_result.append("1. Размонтирование: sudo umount /dev/sda*")
            self.flash_result.append("2. Запись нулей: sudo dd if=/dev/zero of=/dev/sda bs=1M count=100")
            self.flash_result.append("3. Создание раздела: sudo fdisk /dev/sda")
            self.flash_result.append("4. Форматирование: sudo mkfs.fat -F 32 /dev/sda1")

    def scan_custom_disk(self):
        """Сканирование выбранного диска"""
        device = self.custom_path.currentText()
        if not device:
            return

        self.disk_info.clear()
        self.disk_info.append(f"Сканирование {device}...")

        # SMART
        smart_output = subprocess.run(f"sudo smartctl -a {device}",
                                      shell=True, capture_output=True, text=True)
        self.disk_info.append(f"\n=== SMART ===\n{smart_output.stdout}")

    def mount_disk(self):
        """Монтирование диска"""
        device = self.custom_path.currentText()
        mount_point = "/mnt/disk"
        os.makedirs(mount_point, exist_ok=True)
        subprocess.run(f"sudo mount {device} {mount_point}", shell=True)
        self.disk_info.append(f"Смонтировано в {mount_point}")

    def unmount_disk(self):
        """Размонтирование диска"""
        device = self.custom_path.currentText()
        subprocess.run(f"sudo umount {device}", shell=True)
        self.disk_info.append(f"Размонтировано {device}")

    def browse_image(self):
        """Выбор образа"""
        path, _ = QFileDialog.getOpenFileName(self, "Выберите образ", "", "Images (*.img *.iso)")
        if path:
            self.image_path.addItem(path)

    def analyze_image(self):
        """Анализ образа"""
        image = self.image_path.currentText()
        if not image:
            return

        self.recovery_log.append(f"Анализ {image}...")
        output = subprocess.run(f"file {image}", shell=True, capture_output=True, text=True)
        self.recovery_log.append(output.stdout)

    def recover_files(self):
        """Восстановление файлов"""
        image = self.image_path.currentText()
        if not image:
            return

        dest_dir = QFileDialog.getExistingDirectory(self, "Папка для восстановления")
        if dest_dir:
            self.recovery_log.append(f"Восстановление из {image} в {dest_dir}...")
            self.recovery_log.append("Используйте: sudo photorec {image}")

    def launch_gparted(self):
        """Запуск GParted"""
        reply = QMessageBox.question(
            self, "⚠️ ВНИМАНИЕ",
            "GParted может УНИЧТОЖИТЬ данные всех дисков!\n"
            "Вы уверены, что хотите продолжить?\n\n"
            "Прочитайте инструкцию перед использованием!",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )

        if reply == QMessageBox.Yes:
            subprocess.Popen("sudo gparted", shell=True)
            self.partition_log.append("GParted запущен")


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")

    # Темная тема
    palette = app.palette()
    palette.setColor(palette.Window, QColor(53, 53, 53))
    palette.setColor(palette.WindowText, Qt.white)
    palette.setColor(palette.Base, QColor(25, 25, 25))
    palette.setColor(palette.AlternateBase, QColor(53, 53, 53))
    palette.setColor(palette.ToolTipBase, Qt.white)
    palette.setColor(palette.ToolTipText, Qt.white)
    palette.setColor(palette.Text, Qt.white)
    palette.setColor(palette.Button, QColor(53, 53, 53))
    palette.setColor(palette.ButtonText, Qt.white)
    palette.setColor(palette.BrightText, Qt.red)
    palette.setColor(palette.Link, QColor(42, 130, 218))
    palette.setColor(palette.Highlight, QColor(42, 130, 218))
    palette.setColor(palette.HighlightedText, Qt.black)
    app.setPalette(palette)

    window = DiskDoctorApp()
    window.show()

    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
