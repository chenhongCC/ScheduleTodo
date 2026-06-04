import json
import calendar
import random
import re
import sys
import uuid
from datetime import datetime, timedelta
from pathlib import Path
import tkinter as tk
from tkinter import messagebox


APP_DIR = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
DATA_FILE = APP_DIR / "schedule_data.json"
LOG_FILE = APP_DIR / "schedule_todo.log"
REMINDER_LEAD = timedelta(hours=1)
TRANSPARENT = "#ff00ff"
CARD_WIDTH = 176
CARD_HEIGHT = 108
PANEL_WIDTH = 390
PANEL_HEIGHT = 560
PANEL_BG = "#ffffff"
PRIMARY = "#4b43f4"
TEXT_DARK = "#34495e"
TEXT_MUTED = "#aeb8c6"
EMPTY_CARD_TEXTS = ["都做完啦！", "开心！", "o(*￣▽￣*)ブ", "无事小神仙~"]
AUTO_START_NAME = "ScheduleTodo"


def start_of_day(value):
    return value.replace(hour=0, minute=0, second=0, microsecond=0)


def end_of_day(value):
    return start_of_day(value) + timedelta(days=1)


def start_of_week(value):
    return start_of_day(value) - timedelta(days=value.weekday())


def start_of_calendar_week(value):
    return start_of_day(value) - timedelta(days=(value.weekday() + 1) % 7)


def log(message):
    try:
        LOG_FILE.write_text(
            f"{datetime.now().isoformat(timespec='seconds')} {message}\n",
            encoding="utf-8",
        )
    except OSError:
        pass


def startup_command():
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    return f'"{sys.executable}" "{Path(__file__).resolve()}"'


def enable_auto_start():
    if sys.platform != "win32":
        return
    try:
        import winreg

        key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, AUTO_START_NAME, 0, winreg.REG_SZ, startup_command())
        log(f"auto_start enabled command={startup_command()}")
    except OSError as exc:
        log(f"auto_start failed error={exc}")


def parse_task(text, now=None):
    now = now or datetime.now()
    raw = text.strip()
    if not raw:
        raise ValueError("请输入事项")

    working = raw
    date_value = now.date()

    month_day = re.search(r"(?:(\d{4})[年/-])?(\d{1,2})[月/-](\d{1,2})[日号]?", working)
    if month_day:
        year = int(month_day.group(1) or now.year)
        month = int(month_day.group(2))
        day = int(month_day.group(3))
        date_value = datetime(year, month, day).date()
        working = working.replace(month_day.group(0), " ")
    elif "明天" in working:
        date_value = (now + timedelta(days=1)).date()
        working = working.replace("明天", " ")
    elif "后天" in working:
        date_value = (now + timedelta(days=2)).date()
        working = working.replace("后天", " ")
    elif "今天" in working:
        date_value = now.date()
        working = working.replace("今天", " ")
    else:
        week_match = re.search(r"(?:本周|这周|周|星期|礼拜)([一二三四五六日天1-7])", working)
        if week_match:
            week_map = {
                "一": 0,
                "二": 1,
                "三": 2,
                "四": 3,
                "五": 4,
                "六": 5,
                "日": 6,
                "天": 6,
                "1": 0,
                "2": 1,
                "3": 2,
                "4": 3,
                "5": 4,
                "6": 5,
                "7": 6,
            }
            target_weekday = week_map[week_match.group(1)]
            base = start_of_week(now)
            date_value = (base + timedelta(days=target_weekday)).date()
            working = working.replace(week_match.group(0), " ")

    period = None
    if re.search(r"下午|晚上|傍晚", working):
        period = "pm"
    elif re.search(r"上午|早上|早晨|中午", working):
        period = "am"

    time_match = re.search(r"(\d{1,2})(?:[:：点时](\d{1,2})?)?", working)
    if not time_match:
        raise ValueError("请带上时间，例如：今天 10:30 展厅接待省领导")

    hour = int(time_match.group(1))
    minute = int(time_match.group(2) or 0)
    if period == "pm" and hour < 12:
        hour += 12
    if "中午" in working and hour < 11:
        hour += 12
    if hour > 23 or minute > 59:
        raise ValueError("时间格式不正确")

    working = re.sub(r"上午|下午|晚上|傍晚|早上|早晨|中午", " ", working)
    working = working.replace(time_match.group(0), " ")
    title = re.sub(r"[\s,，。；;：:-]+", " ", working).strip()
    if not title:
        raise ValueError("请填写事件内容")

    scheduled_at = datetime.combine(date_value, datetime.min.time()).replace(hour=hour, minute=minute)
    return {
        "id": str(uuid.uuid4()),
        "title": title,
        "scheduled_at": scheduled_at.isoformat(timespec="minutes"),
        "done": False,
        "reminded": False,
        "created_at": now.isoformat(timespec="seconds"),
    }


class ScheduleStore:
    def __init__(self, path):
        self.path = path
        self.tasks = []
        self.load()

    def load(self):
        if not self.path.exists():
            self.tasks = []
            return
        try:
            self.tasks = json.loads(self.path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            self.tasks = []

    def save(self):
        self.path.write_text(
            json.dumps(self.tasks, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def add(self, task):
        self.tasks.append(task)
        self.save()

    def update(self, task_id, **changes):
        for task in self.tasks:
            if task["id"] == task_id:
                task.update(changes)
                self.save()
                return

    def delete(self, task_id):
        self.tasks = [task for task in self.tasks if task["id"] != task_id]
        self.save()

    def by_time(self):
        return sorted(
            self.tasks,
            key=lambda item: datetime.fromisoformat(item["scheduled_at"]),
        )


class ScheduleTodoApp:
    def __init__(self):
        self.store = ScheduleStore(DATA_FILE)
        self.expanded = False
        self.drag_offset = (0, 0)
        self.drag_started_at = (0, 0)
        self.was_dragged = False
        self.submit_status_job = None
        self.selected_date = datetime.now().date()
        self.visible_week_start = start_of_calendar_week(datetime.now())
        self.empty_card_text = random.choice(EMPTY_CARD_TEXTS)

        self.root = tk.Tk()
        self.root.title("悬浮日程")
        self.root.withdraw()
        self.root.geometry(f"{CARD_WIDTH}x{CARD_HEIGHT}")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.configure(bg=TRANSPARENT)
        try:
            self.root.wm_attributes("-transparentcolor", TRANSPARENT)
        except tk.TclError:
            pass
        self.context_menu = tk.Menu(self.root, tearoff=False)
        self.context_menu.add_command(label="退出", command=self.quit_app)

        self.panel = tk.Toplevel(self.root)
        self.panel.withdraw()
        self.panel.title("今日事项")
        self.panel.geometry(f"{PANEL_WIDTH}x{PANEL_HEIGHT}")
        self.panel.attributes("-topmost", True)
        self.panel.configure(bg=PANEL_BG)
        self.panel.protocol("WM_DELETE_WINDOW", self.toggle_panel)

        self.build_card()
        self.build_panel()
        self.refresh()
        self.check_reminders()

    def build_card(self):
        self.card = tk.Canvas(self.root, width=CARD_WIDTH, height=CARD_HEIGHT, highlightthickness=0, bg=TRANSPARENT)
        self.card.pack(fill="both", expand=True)
        self.card.bind("<ButtonPress-1>", self.start_drag)
        self.card.bind("<B1-Motion>", self.drag)
        self.card.bind("<ButtonRelease-1>", self.stop_drag)
        self.card.bind("<Button-3>", self.show_context_menu)

        self.card.create_round_rect = self.round_rect
        self.card.create_round_rect(10, 14, 166, 96, radius=18, fill="#ffffff", outline="#edf0f6")
        self.card.create_oval(20, 11, 48, 39, fill="#d9d6ff", outline="")
        self.card.create_text(34, 25, text="✓", fill=PRIMARY, font=("Microsoft YaHei UI", 12, "bold"))

        self.title_text = self.card.create_text(
            55, 34, text="今日待办", anchor="w", fill=TEXT_DARK, font=("Microsoft YaHei UI", 12, "bold")
        )
        self.today_count = self.card.create_text(
            88, 66, text="0/0", anchor="center", fill=PRIMARY, font=("Microsoft YaHei UI", 21, "bold")
        )
        self.week_count = self.card.create_text(
            88, 88, text="本周待办：0/0", anchor="center", fill=TEXT_MUTED, font=("Microsoft YaHei UI", 8)
        )

    def build_panel(self):
        header = tk.Frame(self.panel, bg=PANEL_BG)
        header.pack(fill="x", padx=18, pady=(18, 10))
        tk.Label(
            header,
            text="Schedule",
            bg=PANEL_BG,
            fg=TEXT_DARK,
            font=("Microsoft YaHei UI", 18, "bold"),
        ).pack(side="left")
        tk.Label(
            header,
            text="日程",
            bg=PANEL_BG,
            fg=TEXT_MUTED,
            font=("Microsoft YaHei UI", 10, "bold"),
        ).pack(side="left", padx=(8, 0), pady=(6, 0))

        self.calendar_canvas = tk.Canvas(self.panel, width=PANEL_WIDTH - 36, height=88, bg=PANEL_BG, highlightthickness=0)
        self.calendar_canvas.pack(fill="x", padx=18, pady=(0, 8))

        divider = tk.Frame(self.panel, bg="#edf0f6", height=2)
        divider.pack(fill="x", pady=(0, 8))

        list_shell = tk.Frame(self.panel, bg=PANEL_BG)
        list_shell.pack(fill="both", expand=True, padx=18, pady=(0, 8))
        self.list_canvas = tk.Canvas(list_shell, bg=PANEL_BG, highlightthickness=0)
        self.list_scrollbar = tk.Scrollbar(list_shell, orient="vertical", command=self.list_canvas.yview)
        self.list_frame = tk.Frame(self.list_canvas, bg=PANEL_BG)
        self.list_window = self.list_canvas.create_window((0, 0), window=self.list_frame, anchor="nw")
        self.list_canvas.configure(yscrollcommand=self.list_scrollbar.set)
        self.list_canvas.pack(side="left", fill="both", expand=True)
        self.list_scrollbar.pack(side="right", fill="y")
        self.list_frame.bind("<Configure>", self.update_list_scrollregion)
        self.list_canvas.bind("<Configure>", self.update_list_width)
        self.list_canvas.bind("<MouseWheel>", self.on_list_mousewheel)
        list_shell.bind("<Enter>", self.bind_list_mousewheel)
        list_shell.bind("<Leave>", self.unbind_list_mousewheel)
        self.list_canvas.bind("<Enter>", self.bind_list_mousewheel)
        self.list_frame.bind("<Enter>", self.bind_list_mousewheel)

        self.submit_status = tk.Label(
            self.panel,
            text="",
            bg=PANEL_BG,
            fg="#a7a08b",
            font=("Microsoft YaHei UI", 10),
            anchor="w",
        )
        self.submit_status.pack(fill="x", padx=18, pady=(0, 6))

        input_frame = tk.Frame(self.panel, bg=PANEL_BG)
        input_frame.pack(fill="x", padx=18, pady=(0, 18))
        self.entry = tk.Entry(
            input_frame,
            bg="#f7f8fb",
            fg="#202020",
            relief="flat",
            font=("Microsoft YaHei UI", 11),
        )
        self.entry.pack(side="left", fill="x", expand=True, ipady=9)
        self.entry.insert(0, "请输入时间和事项")
        self.entry.bind("<FocusIn>", self.clear_placeholder)
        self.entry.bind("<Return>", lambda event: self.add_task())
        self.send_button = tk.Canvas(
            input_frame,
            width=42,
            height=40,
            bg=PANEL_BG,
            highlightthickness=0,
            cursor="hand2",
        )
        self.send_button.pack(side="left", padx=(8, 0))
        self.draw_send_icon()
        self.send_button.bind("<Button-1>", lambda _event: self.add_task())

    def draw_send_icon(self):
        self.send_button.delete("all")
        self.send_button.create_line(
            8,
            10,
            34,
            24,
            8,
            36,
            13,
            25,
            25,
            24,
            13,
            23,
            8,
            10,
            fill="#515151",
            width=2,
            joinstyle="round",
            capstyle="round",
        )
        self.send_button.create_line(13, 23, 25, 24, fill="#515151", width=2, capstyle="round")

    def update_list_scrollregion(self, _event=None):
        self.list_canvas.configure(scrollregion=self.list_canvas.bbox("all"))

    def update_list_width(self, event):
        self.list_canvas.itemconfigure(self.list_window, width=event.width)

    def on_list_mousewheel(self, event):
        self.list_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def bind_list_mousewheel(self, _event=None):
        self.panel.bind_all("<MouseWheel>", self.on_list_mousewheel)

    def unbind_list_mousewheel(self, _event=None):
        self.panel.unbind_all("<MouseWheel>")

    def round_rect(self, x1, y1, x2, y2, radius=20, **kwargs):
        points = [
            x1 + radius,
            y1,
            x2 - radius,
            y1,
            x2,
            y1,
            x2,
            y1 + radius,
            x2,
            y2 - radius,
            x2,
            y2,
            x2 - radius,
            y2,
            x1 + radius,
            y2,
            x1,
            y2,
            x1,
            y2 - radius,
            x1,
            y1 + radius,
            x1,
            y1,
        ]
        return self.card.create_polygon(points, smooth=True, **kwargs)

    def start_drag(self, event):
        self.drag_offset = (event.x, event.y)
        self.drag_started_at = (event.x_root, event.y_root)
        self.was_dragged = False

    def drag(self, event):
        if abs(event.x_root - self.drag_started_at[0]) > 4 or abs(event.y_root - self.drag_started_at[1]) > 4:
            self.was_dragged = True
        x = self.root.winfo_x() + event.x - self.drag_offset[0]
        y = self.root.winfo_y() + event.y - self.drag_offset[1]
        self.root.geometry(f"+{x}+{y}")
        if self.expanded:
            self.place_panel()

    def stop_drag(self, _event):
        if not self.was_dragged:
            self.toggle_panel()
        self.was_dragged = False

    def show_context_menu(self, event):
        self.context_menu.tk_popup(event.x_root, event.y_root)

    def quit_app(self):
        self.unbind_list_mousewheel()
        try:
            self.panel.destroy()
        except tk.TclError:
            pass
        self.root.destroy()

    def clear_placeholder(self, _event):
        if self.entry.get() == "请输入时间和事项":
            self.entry.delete(0, "end")

    def toggle_panel(self, event=None):
        self.expanded = not self.expanded
        if self.expanded:
            self.place_panel()
            self.panel.deiconify()
            self.panel.lift()
            self.panel.attributes("-topmost", True)
            log(f"panel opened geometry={self.panel.geometry()}")
        else:
            self.panel.withdraw()
            log("panel closed")

    def place_panel(self):
        self.root.update_idletasks()
        screen_width = self.root.winfo_screenwidth()
        screen_height = self.root.winfo_screenheight()
        x = self.root.winfo_x() + self.root.winfo_width() + 8
        y = self.root.winfo_y()
        if x + PANEL_WIDTH > screen_width:
            x = max(0, self.root.winfo_x() - PANEL_WIDTH - 8)
        max_y = max(0, screen_height - PANEL_HEIGHT - 90)
        y = min(max(20, y), max_y)
        self.panel.geometry(f"{PANEL_WIDTH}x{PANEL_HEIGHT}+{x}+{y}")

    def place_card(self):
        self.root.update_idletasks()
        x = max(20, self.root.winfo_screenwidth() - CARD_WIDTH - 80)
        y = max(20, self.root.winfo_screenheight() - CARD_HEIGHT - 110)
        self.root.geometry(f"{CARD_WIDTH}x{CARD_HEIGHT}+{x}+{y}")

    def add_task(self):
        try:
            task = parse_task(self.entry.get())
        except ValueError as exc:
            messagebox.showwarning("无法添加", str(exc), parent=self.panel)
            return
        self.store.add(task)
        scheduled_at = datetime.fromisoformat(task["scheduled_at"])
        self.selected_date = scheduled_at.date()
        self.visible_week_start = start_of_calendar_week(scheduled_at)
        self.entry.delete(0, "end")
        self.refresh()
        self.show_submit_status()

    def show_submit_status(self):
        self.submit_status.configure(text="已提交事项")
        if self.submit_status_job:
            self.root.after_cancel(self.submit_status_job)
        self.submit_status_job = self.root.after(3000, lambda: self.submit_status.configure(text=""))

    def set_done(self, task_id, value):
        self.store.update(task_id, done=value)
        self.refresh()

    def delete_task(self, task_id):
        self.store.delete(task_id)
        self.refresh()

    def tasks_for_range(self, start, end):
        tasks = []
        for task in self.store.tasks:
            scheduled_at = datetime.fromisoformat(task["scheduled_at"])
            if start <= scheduled_at < end:
                tasks.append(task)
        return tasks

    def tasks_for_date(self, value):
        start = datetime.combine(value, datetime.min.time())
        return self.tasks_for_range(start, start + timedelta(days=1))

    def select_date(self, value):
        if not self.tasks_for_date(value):
            return
        self.selected_date = value
        self.refresh()

    def change_week(self, delta):
        self.visible_week_start = self.visible_week_start + timedelta(days=7 * delta)
        self.refresh()

    def refresh(self):
        now = datetime.now()
        today_tasks = self.tasks_for_range(start_of_day(now), end_of_day(now))
        week_tasks = self.tasks_for_range(start_of_week(now), start_of_week(now) + timedelta(days=7))
        selected_tasks = self.tasks_for_date(self.selected_date)
        selected_pending = sum(not task["done"] for task in selected_tasks)
        today_pending = sum(not task["done"] for task in today_tasks)
        week_pending = sum(not task["done"] for task in week_tasks)
        if today_pending == 0:
            self.card.itemconfigure(
                self.today_count,
                text=self.empty_card_text,
                font=("Microsoft YaHei UI", 8, "bold"),
            )
        else:
            self.card.itemconfigure(
                self.today_count,
                text=f"{today_pending}/{len(today_tasks)}",
                font=("Microsoft YaHei UI", 21, "bold"),
            )
        self.card.itemconfigure(self.week_count, text=f"本周待办：{week_pending}/{len(week_tasks)}")
        self.refresh_calendar(selected_pending, len(selected_tasks))
        self.refresh_task_list(selected_tasks)

    def refresh_calendar(self, pending_count, total_count):
        canvas = self.calendar_canvas
        canvas.delete("all")
        width = PANEL_WIDTH - 36
        for tag in ("prev_week", "next_week"):
            canvas.tag_unbind(tag, "<Button-1>")

        selected = datetime.combine(self.selected_date, datetime.min.time())
        canvas.create_text(18, 12, text="‹", fill=PRIMARY, font=("Microsoft YaHei UI", 20, "bold"), tags=("prev_week",))
        canvas.create_text(width - 18, 12, text="›", fill=PRIMARY, font=("Microsoft YaHei UI", 20, "bold"), tags=("next_week",))
        canvas.tag_bind("prev_week", "<Button-1>", lambda _event: self.change_week(-1))
        canvas.tag_bind("next_week", "<Button-1>", lambda _event: self.change_week(1))
        canvas.create_text(
            width // 2,
            15,
            text=f"{self.selected_date.month}月{self.selected_date.day}日  {total_count} TASKS  {pending_count} 未完成",
            fill=TEXT_DARK,
            font=("Microsoft YaHei UI", 10, "bold"),
        )

        weekdays = ["S", "M", "T", "W", "T", "F", "S"]
        week_start = self.visible_week_start
        gap = width / 7
        for index, label in enumerate(weekdays):
            x = int(gap * index + gap / 2)
            day = week_start + timedelta(days=index)
            day_tasks = self.tasks_for_date(day.date())
            has_tasks = bool(day_tasks)
            is_selected = day.date() == selected.date()
            is_selected_with_tasks = is_selected and has_tasks
            tag = f"date_{index}"
            label_fill = "#66707f" if has_tasks else "#d5dbe5"
            canvas.create_text(x, 38, text=label, fill=label_fill, font=("Microsoft YaHei UI", 9, "bold"), tags=(tag,))
            if is_selected_with_tasks:
                canvas.create_oval(x - 18, 50, x + 18, 86, fill=PRIMARY, outline="", tags=(tag,))
                fill = "#ffffff"
            elif has_tasks:
                fill = TEXT_DARK
            else:
                fill = "#d5dbe5"
            canvas.create_text(x, 68, text=str(day.day), fill=fill, font=("Microsoft YaHei UI", 11, "bold"), tags=(tag,))
            if has_tasks:
                dot_fill = "#ffffff" if is_selected_with_tasks else "#9aa5b1"
                canvas.create_oval(x - 2, 82, x + 2, 86, fill=dot_fill, outline="", tags=(tag,))
                canvas.tag_bind(tag, "<Button-1>", lambda _event, value=day.date(): self.select_date(value))
                canvas.tag_bind(tag, "<Enter>", lambda _event, item=tag: canvas.configure(cursor="hand2"))
                canvas.tag_bind(tag, "<Leave>", lambda _event: canvas.configure(cursor=""))

    def refresh_task_list(self, today_tasks):
        for child in self.list_frame.winfo_children():
            child.destroy()

        pending = [task for task in today_tasks if not task["done"]]
        done = [task for task in today_tasks if task["done"]]
        tasks = pending + done
        if not tasks:
            tk.Label(
                self.list_frame,
                text="暂无事项",
                bg=PANEL_BG,
                fg="#aeb8c6",
                font=("Microsoft YaHei UI", 12, "bold"),
            ).pack(anchor="center", pady=42)
            return

        for task in tasks:
            self.render_task_card(task)

    def render_task_card(self, task):
        scheduled_at = datetime.fromisoformat(task["scheduled_at"])
        done = task["done"]
        accent = "#2ed67b" if done else "#ff6464"
        status_bg = "#2ed67b" if done else "#ff6464"

        row = tk.Frame(self.list_frame, bg=PANEL_BG)
        row.pack(fill="x", pady=(4, 6))
        tk.Frame(row, bg=accent, width=3, height=54).pack(side="left", fill="y")

        body = tk.Frame(row, bg=PANEL_BG, padx=12, pady=4)
        body.pack(side="left", fill="both", expand=True)

        content_row = tk.Frame(body, bg=PANEL_BG)
        content_row.pack(fill="x")
        tk.Label(
            content_row,
            text=scheduled_at.strftime("%H:%M"),
            bg=PANEL_BG,
            fg=PRIMARY,
            font=("Microsoft YaHei UI", 10, "bold"),
            width=6,
            anchor="w",
        ).pack(side="left")
        tk.Label(
            content_row,
            text=task["title"],
            bg=PANEL_BG,
            fg=TEXT_DARK,
            anchor="w",
            font=("Microsoft YaHei UI", 10, "bold"),
            wraplength=170,
        ).pack(side="left", fill="x", expand=True, padx=(4, 8))

        complete_button = None
        if not done:
            complete_button = tk.Button(
                content_row,
                text="完成",
                command=lambda task_id=task["id"]: self.set_done(task_id, True),
                bg=status_bg,
                fg="#ffffff",
                activebackground=status_bg,
                activeforeground="#ffffff",
                relief="flat",
                font=("Microsoft YaHei UI", 9, "bold"),
                padx=12,
                pady=3,
            )
            complete_button.pack(side="right", padx=(4, 0))

        delete_button = tk.Button(
            content_row,
            text="🗑",
            command=lambda task_id=task["id"]: self.delete_task(task_id),
            bg=PANEL_BG,
            fg=TEXT_MUTED,
            activebackground=PANEL_BG,
            activeforeground="#ff6464",
            relief="flat",
            font=("Microsoft YaHei UI", 11, "bold"),
            padx=3,
            pady=0,
            cursor="hand2",
        )

        def show_delete(_event=None):
            if not delete_button.winfo_ismapped():
                if complete_button is not None:
                    complete_button.pack_forget()
                delete_button.pack(side="right")
                if complete_button is not None:
                    complete_button.pack(side="right", padx=(4, 0))

        def hide_delete(_event=None):
            pointer_x = self.panel.winfo_pointerx()
            pointer_y = self.panel.winfo_pointery()
            target = self.panel.winfo_containing(pointer_x, pointer_y)
            if self.is_descendant(target, row):
                return
            delete_button.pack_forget()

        for widget in (row, body, content_row):
            widget.bind("<Enter>", show_delete)
            widget.bind("<Leave>", hide_delete)
        delete_button.bind("<Enter>", show_delete)
        delete_button.bind("<Leave>", hide_delete)
        if complete_button is not None:
            complete_button.bind("<Enter>", show_delete)
            complete_button.bind("<Leave>", hide_delete)

    @staticmethod
    def is_descendant(widget, ancestor):
        while widget is not None:
            if widget == ancestor:
                return True
            widget = getattr(widget, "master", None)
        return False


    @staticmethod
    def canvas_round_rect(canvas, x1, y1, x2, y2, radius=12, **kwargs):
        points = [
            x1 + radius,
            y1,
            x2 - radius,
            y1,
            x2,
            y1,
            x2,
            y1 + radius,
            x2,
            y2 - radius,
            x2,
            y2,
            x2 - radius,
            y2,
            x1 + radius,
            y2,
            x1,
            y2,
            x1,
            y2 - radius,
            x1,
            y1 + radius,
            x1,
            y1,
        ]
        return canvas.create_polygon(points, smooth=True, **kwargs)

    def check_reminders(self):
        now = datetime.now()
        for task in self.store.by_time():
            if task["done"] or task.get("reminded"):
                continue
            scheduled_at = datetime.fromisoformat(task["scheduled_at"])
            remind_at = scheduled_at - REMINDER_LEAD
            if remind_at <= now < scheduled_at:
                task["reminded"] = True
                self.store.save()
                self.show_reminder(task, scheduled_at)
        self.refresh()
        self.root.after(30000, self.check_reminders)

    def show_reminder(self, task, scheduled_at):
        message = f"{scheduled_at.strftime('%H:%M')}-{task['title']}"
        popup = tk.Toplevel(self.root)
        popup.title("待办提醒")
        popup.geometry("+520+180")
        popup.attributes("-topmost", True)
        popup.configure(bg=PANEL_BG)
        tk.Label(
            popup,
            text="待办提醒",
            bg=PANEL_BG,
            fg=TEXT_DARK,
            font=("Microsoft YaHei UI", 15, "bold"),
            padx=22,
            pady=12,
        ).pack(anchor="w")
        tk.Label(
            popup,
            text=message,
            bg=PANEL_BG,
            fg=PRIMARY,
            font=("Microsoft YaHei UI", 18, "bold"),
            padx=22,
            pady=8,
            wraplength=330,
        ).pack(anchor="w")
        tk.Button(
            popup,
            text="知道了",
            command=popup.destroy,
            bg=PRIMARY,
            fg="#ffffff",
            relief="flat",
            font=("Microsoft YaHei UI", 11, "bold"),
            padx=18,
            pady=6,
        ).pack(anchor="e", padx=22, pady=(8, 18))

    def run(self):
        enable_auto_start()
        self.place_card()
        self.root.deiconify()
        self.root.lift()
        self.root.attributes("-topmost", True)
        log(
            "started "
            f"geometry={self.root.geometry()} "
            f"screen={self.root.winfo_screenwidth()}x{self.root.winfo_screenheight()}"
        )
        self.root.mainloop()


if __name__ == "__main__":
    ScheduleTodoApp().run()
