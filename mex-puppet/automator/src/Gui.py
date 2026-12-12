# Designed with https://visualtkinter.com - paste this file into File > Import there to edit it visually
import importlib
from datetime import datetime
import tkinter as tk
from tkinter import ttk
from tkcalendar import DateEntry

import MexalPupet
import pages.PrintInventoryPage
import pages.PrintArticlesNaturePage
import pages.ExportArticlesArchivePage
import pages.ExportAliasArchivePage
import pages.ExportFornitoriArchivePage
import pages.PrintArticlesCategoriesPage
import utils.DownloadManager
import utils.RtfInventoryParser
import utils.TelegramBoot
import generators.ArticlesGenerator
import generators.CreateArticles
import csv_db.DuckDbInitializer

class TopDateEntry(DateEntry):
  """DateEntry subclass that opens its calendar popup above the entry field."""

  def drop_down(self):
    if self._calendar.winfo_ismapped():
      self._top_cal.withdraw()
    else:
      self._validate_date()
      date = self.parse_date(self.get())
      self._top_cal.update_idletasks()
      cal_height = self._top_cal.winfo_reqheight() or self._calendar.winfo_reqheight()
      x = self.winfo_rootx()
      y = max(0, self.winfo_rooty() - cal_height)
      if self.winfo_toplevel().attributes("-topmost"):
        self._top_cal.attributes("-topmost", True)
      else:
        self._top_cal.attributes("-topmost", False)
      self._top_cal.geometry("+%i+%i" % (x, y))
      self._top_cal.deiconify()
      self._calendar.focus_set()
      self._calendar.selection_set(date)


class Gui:
  def __init__(self, cmd):
    self.cmd = cmd
    self.root = tk.Tk()
    self.root.title("mex-puppet")
    self.root.geometry("450x540+20+340")

    self.logs = tk.Label(self.root, text="Logs")
    self.logs.place(x=16, y=10, width=90, height=26)

    self.log_dest = tk.Text(self.root)
    self.log_dest.place(x=10, y=40, width=420, height=200)

    self.separator1 = ttk.Separator(self.root, orient="horizontal")
    self.separator1.place(x=10, y=250, width=380, height=20)

    self.start = tk.Button(self.root, text="Open", command=self.go_to_login_page)
    self.start.place(x=10, y=260, width=80, height=30)

    self.login = tk.Button(self.root, text="Login", command=self.do_login_and_choose_role)
    self.login.place(x=95, y=260, width=80, height=30)

    self.logout = tk.Button(self.root, text="Logout", command=self.do_logout)
    self.logout.place(x=180, y=260, width=80, height=30)

    self.export_inventario_btn = tk.Button(self.root, text="Esporta Inventario", command=self.export_inventario)
    self.export_inventario_btn.place(x=10, y=310, width=150, height=30)

    self.ref_date_label = tk.Label(self.root, text="Data rif.:")
    self.ref_date_label.place(x=170, y=310, width=70, height=30)

    self.ref_date_entry = TopDateEntry(
      self.root,
      date_pattern="dd/mm/yyyy",
      locale="it_IT",
    )
    self.ref_date_entry.place(x=245, y=310, width=120, height=30)

    self.exp_archive_lbl = tk.Label(self.root, text="Esporta archivi CSV:")
    self.exp_archive_lbl.place(x=10, y=360, width=150, height=30)
    self.export_archive_article_btn = tk.Button(self.root, text="Articoli", command=self.export_archivi_articoli)
    self.export_archive_article_btn.place(x=160, y=360, width=80, height=30)
    self.export_archive_alias_btn = tk.Button(self.root, text="Alias", command=self.export_archivi_alias)
    self.export_archive_alias_btn.place(x=250, y=360, width=80, height=30)
    self.export_archive_fornitori_btn = tk.Button(self.root, text="Fornitori", command=self.export_archivi_fornitori)
    self.export_archive_fornitori_btn.place(x=340, y=360, width=80, height=30)
    self.export_archive_nature_btn = tk.Button(self.root, text="Nature Art.", command=self.export_articles_nature)
    self.export_archive_nature_btn.place(x=160, y=390, width=80, height=30)    
    self.export_archive_cat_btn = tk.Button(self.root, text="Cat. Art.", command=self.export_articles_categories)
    self.export_archive_cat_btn.place(x=250, y=390, width=70, height=30)    

    self.generate_lbl = tk.Label(self.root, text="Generate XLSX files:")
    self.generate_lbl.place(x=10, y=460, width=150, height=30)
    self.generate_article_btn = tk.Button(self.root, text="Weekly", command=self.generate_xlsx_files)
    self.generate_article_btn.place(x=160, y=460, width=80, height=30)

    self.send_lbl = tk.Label(self.root, text="Send current folder:")
    self.send_lbl.place(x=10, y=500, width=150, height=30)
    self.send_telegram_btn = tk.Button(self.root, text="Telegram", command=self.send_reports)
    self.send_telegram_btn.place(x=160, y=500, width=80, height=30)

  def start_mainloop(self):
    self.root.mainloop()

  def _reload_modules(self):
    try:
      importlib.reload(utils.DownloadManager)
      importlib.reload(utils.RtfInventoryParser)
      importlib.reload(utils.TelegramBoot)
      importlib.reload(pages.PrintInventoryPage)
      importlib.reload(pages.PrintArticlesNaturePage)
      importlib.reload(pages.ExportArticlesArchivePage)
      importlib.reload(pages.PrintArticlesCategoriesPage)
      importlib.reload(pages.ExportAliasArchivePage)
      importlib.reload(pages.ExportFornitoriArchivePage)
      importlib.reload(generators.ArticlesGenerator)
      importlib.reload(generators.CreateArticles)
      importlib.reload(csv_db.DuckDbInitializer)
      importlib.reload(MexalPupet)
      self.cmd.__class__ = MexalPupet.MexalPuppet
    except Exception as e:
      self.cmd.logger.error(f"Error reloading modules: {e}")

  def go_to_login_page(self):
    self._reload_modules()
    self.cmd.go_to_login_page()

  def do_login_and_choose_role(self):
    self._reload_modules()
    self.cmd.do_login_and_choose_role()
  
  def do_logout(self):
    self._reload_modules()
    self.cmd.do_logout()

  def export_inventario(self):
    self._reload_modules()
    selected_date = self.ref_date_entry.get_date()
    ref_date = datetime.combine(selected_date, datetime.min.time())
    self.cmd.export_inventario(ref_date)

  def export_archivi_articoli(self):
    self._reload_modules()
    self.cmd.export_archivi_articoli()

  def export_archivi_alias(self):
    self._reload_modules()
    self.cmd.export_archivi_alias()

  def export_archivi_fornitori(self):
    self._reload_modules()
    self.cmd.export_archivi_fornitori()
  
  def export_articles_nature(self):
    self._reload_modules()
    self.cmd.export_articles_nature()
  
  def export_articles_categories(self):
    self._reload_modules()
    self.cmd.export_articles_categories()

  def generate_xlsx_files(self):
    self._reload_modules()
    self.cmd.generate_xlsx_files()
  
  def send_reports(self):
    self._reload_modules()
    self.cmd.send_reports()
