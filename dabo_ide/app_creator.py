#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Scaffold a minimal, blank Dabo application: the standard project layout, a
runnable main script, a blank main form, and an optional database
connection.

This deliberately does *not* generate any table-bound pages, menus, or
business objects. Use the Quick Layout Wizard (and other tools like it)
from inside the Class Designer to build those out incrementally, once the
app exists -- rather than getting a fixed, one-shot generated shape.
"""

import json
import os
import re
import subprocess
from pathlib import Path

import dabo
from dabo import events
from dabo import ui
from dabo.application import dApp
from dabo.lib.connParser import createXML
from dabo.localization import _
from dabo.ui.dialogs import Wizard
from dabo.ui.dialogs import WizardPage

from dabo_ide.cxn_editor import EditorForm

NEW_CONNECTION_LABEL = _("Create New Connection...")
NO_CONNECTION_LABEL = _("(No Database Connection)")

DB_DRIVER_DEPENDENCIES = {
    # psycopg2-binary ships prebuilt wheels; plain psycopg2 requires a
    # local libpq/pg_config toolchain and fails to build under uv.
    "PostgreSQL": "psycopg2-binary",
    "MySQL": "pymysql",
    "MsSQL": "pymssql",
    # SQLite uses the stdlib sqlite3 module; no extra dependency.
}

# TEMPORARY (development only): point new apps' "dabo" dependency at this
# local editable checkout instead of PyPI, so they immediately pick up
# in-progress fixes (like the DesignerClassConverter JSON fix) that haven't
# been released yet. Set back to None once dabo ships a release containing
# those fixes -- new apps will then depend on the published PyPI package
# again, matching how dabo_ide itself pins "dabo" in its own pyproject.toml.
LOCAL_DABO_PATH = "/Users/ed/projects/development/dabo"


# --------------------------------------------------------------------------
# File content generation. Each generated file is a small, readable
# f-string -- not a giant shared text-blob template -- so a new app's
# shape is easy to reason about and to extend later.
# --------------------------------------------------------------------------


def safe_package_name(app_name):
    """Return a PEP 508-safe project name for pyproject.toml."""
    safe = re.sub(r"[^A-Za-z0-9._-]+", "-", app_name).lower()
    return safe or "dabo-app"


def build_pyproject_toml(app_name, db_type=None):
    dependencies = ["dabo"]
    db_dependency = DB_DRIVER_DEPENDENCIES.get(db_type or "")
    if db_dependency:
        dependencies.append(db_dependency)
    deps_toml = ",\n    ".join(f'"{dep}"' for dep in dependencies)

    local_dabo_source = ""
    if LOCAL_DABO_PATH:
        local_dabo_source = f"""
[tool.uv.sources]
dabo = {{ path = "{LOCAL_DABO_PATH}", editable = true }}
"""

    return f"""[project]
name = "{safe_package_name(app_name)}"
version = "0.1.0"
description = "A Dabo application"
requires-python = ">=3.12"
dependencies = [
    {deps_toml}
]

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build]
# Only include real Python packages by default
only-packages = true
{local_dabo_source}"""


def build_go_sh(app_name):
    return f"""#!/bin/sh
# go.sh
# Launches {app_name} using uv.
cd "$(dirname "$0")"
uv run python "{app_name}.py"
"""


def build_app_py(app_key, app_name):
    return f'''# -*- coding: utf-8 -*-
from dabo.application import dApp
from dabo.localization import _
from version import __version__


class App(dApp):
    def initProperties(self):
        self.BasePrefKey = "{app_key}"
        self.setAppInfo("appShortName", "{app_name}")
        self.setAppInfo("appName", "{app_name}")
        self.setAppInfo("appDescription", _("Describe your app."))
        self.setAppInfo("appVersion", __version__)
'''


def build_version_py():
    return """# -*- coding: utf-8 -*-

# This is the central place to keep your application's version updated.
__version__ = "0.1.0"
"""


def build_main_py(app_name, connection_name=None):
    connection_setup = ""
    if connection_name:
        connection_setup = (
            "\n# Set up a shared connection that bizobjs can use:\n"
            f'app.dbConnection = app.getConnectionByName("{connection_name}")\n'
        )
    return f'''#!/usr/bin/env python
# -*- coding: utf-8 -*-
from dabo import biz
from dabo import db
from dabo import lib
from dabo import ui

from app import App
from ui import FrmMain

app = App()

# Set this before setup(): dApp.setup() auto-instantiates MainFormClass as
# the app's MainForm. Leaving this unset would still work (dApp falls back
# to a generic dabo.ui.dFormMain), but that generic form and our own
# FrmMain would then both exist as top-level windows -- and since both are
# dFormMain subclasses, each tries to close the other on Quit, recursing
# forever.
app.MainFormClass = FrmMain


def merge_modules(primary, additive):
    """Merge one module's namespace into another.

    This app's own biz/db/lib/ui packages share their names with dabo's
    top-level packages of the same name. Merging lets code refer to
    e.g. ``app.biz.Whatever`` the same way regardless of whether
    ``Whatever`` comes from dabo itself or from this app.

    Dunder attributes (__name__, __package__, etc.) are skipped: copying
    them would overwrite ``primary``'s own module identity, which breaks
    relative imports inside dabo's own code the first time something
    triggers one lazily (e.g. dabo.ui.callEvery's "from .timer import
    dTimer" starts resolving against the wrong package).
    """
    for name, value in additive.__dict__.items():
        if not name.startswith("__"):
            setattr(primary, name, value)


def import_and_merge_local_modules():
    import biz as local_biz
    import db as local_db
    import lib as local_lib
    import ui as local_ui

    merge_modules(biz, local_biz)
    merge_modules(db, local_db)
    merge_modules(lib, local_lib)
    merge_modules(ui, local_ui)


app.BasePrefKey = "{app_name}"
app.setup()

import_and_merge_local_modules()

app.db = db
app.biz = biz
app.ui = ui
{connection_setup}
app.start()
'''


def build_frm_main_json():
    """A blank main-form design, in the Class Designer's JSON format.

    This is a real, minimal Class Designer file -- open it directly in
    the Class Designer to build the form out visually. The shape matches
    what the Class Designer's own "New Design" gives a fresh sizer-based
    form: a top-level vertical sizer holding a content panel (its own
    vertical sizer), holding one empty "LayoutPanel" slot ready for
    whatever gets added first.
    """
    layout_panel = {
        "name": "dPanel",
        "attributes": {
            "designerClass": "LayoutPanel",
        },
    }
    inner_sizer = {
        "name": "dSizer",
        "attributes": {
            "designerClass": "LayoutSizer",
            "Orientation": "Vertical",
            "SlotCount": "1",
        },
        "children": [layout_panel],
    }
    main_panel = {
        "name": "dPanel",
        "attributes": {
            "designerClass": "LayoutBasePanel",
            "sizerInfo": "{'Expand': True, 'Proportion': 1}",
        },
        "children": [inner_sizer],
    }
    outer_sizer = {
        "name": "dSizer",
        "attributes": {
            "designerClass": "LayoutSizer",
            "Orientation": "Vertical",
            "SlotCount": "1",
        },
        "children": [main_panel],
    }
    design = {
        "name": "dFormMain",
        "attributes": {
            "designerClass": "DesignerForm",
            "Name": "FrmMain",
            "Caption": "FrmMain",
            "Width": "640",
            "Height": "480",
        },
        "children": [outer_sizer],
    }
    return json.dumps(design, indent=4)


def build_ui_init_py():
    return """# -*- coding: utf-8 -*-
import os

from dabo import ui as _dabo_ui

_here = os.path.dirname(__file__)

# FrmMain is a Class Designer file (frm_main.json), not a hand-written
# Python module -- open it directly in the Class Designer to build it
# out visually. dabo's createClass() dynamically builds the live class
# from it.
FrmMain = _dabo_ui.createClass(os.path.join(_here, "frm_main.json"))
"""


def build_biz_init_py():
    return """# -*- coding: utf-8 -*-
# Business objects added by tools like the Quick Layout Wizard get their
# imports appended below.
"""


def build_db_init_py():
    return """# -*- coding: utf-8 -*-
# To make database-related functions/classes available from the
# Application.db namespace, import them by name here.
"""


# --------------------------------------------------------------------------
# Scaffolding
# --------------------------------------------------------------------------


def create_base_app(app_dir, app_name, connection_info=None):
    """Create a minimal, blank Dabo application at ``app_dir``.

    ``connection_info``, if given, is a dict with the keys dabo's
    connection XML format expects: dbtype, host, database, user,
    password, port, name. A ``db/default.cnxml`` file is written from it.

    Returns the app directory as a ``Path``.
    """
    app_dir = Path(app_dir)
    app_dir.mkdir(parents=True, exist_ok=True)
    dabo.makeDaboDirectories(str(app_dir))

    app_key = f"dabo.app.{app_name}"
    connection_name = connection_info["name"] if connection_info else None
    db_type = connection_info["dbtype"] if connection_info else None

    main_script = app_dir / f"{app_name}.py"
    main_script.write_text(build_main_py(app_name, connection_name))
    os.chmod(main_script, 0o744)

    go_sh = app_dir / "go.sh"
    go_sh.write_text(build_go_sh(app_name))
    os.chmod(go_sh, 0o755)

    (app_dir / "app.py").write_text(build_app_py(app_key, app_name))
    (app_dir / "version.py").write_text(build_version_py())
    (app_dir / "pyproject.toml").write_text(build_pyproject_toml(app_name, db_type))

    (app_dir / "ui" / "__init__.py").write_text(build_ui_init_py())
    (app_dir / "ui" / "frm_main.json").write_text(build_frm_main_json())
    (app_dir / "biz" / "__init__.py").write_text(build_biz_init_py())
    (app_dir / "db" / "__init__.py").write_text(build_db_init_py())

    if connection_info:
        xml = createXML(connection_info, encoding="utf-8")
        (app_dir / "db" / "default.cnxml").write_text(xml)

    try:
        subprocess.run(["uv", "sync"], cwd=app_dir, check=False)
    except FileNotFoundError:
        # uv isn't installed/on PATH; leave environment setup to the user.
        pass

    return app_dir


# --------------------------------------------------------------------------
# UI
# --------------------------------------------------------------------------


class PageProjectInfo(WizardPage):
    def createBody(self):
        self.Caption = _("New Application")
        sz = self.Sizer
        sz.DefaultBorder = 10
        sz.DefaultBorderLeft = sz.DefaultBorderRight = True
        sz.appendSpacer(10)

        lbl = ui.dLabel(self, Caption=_("App Name:"))
        self.txtAppName = ui.dTextBox(self)
        hsz = ui.dSizer("h", DefaultSpacing=5)
        hsz.append(lbl)
        hsz.append1x(self.txtAppName)
        sz.append(hsz, "x")
        sz.appendSpacer(10)

        lbl = ui.dLabel(
            self,
            Caption=_(
                "Choose the parent directory. A new folder named after\n"
                "your app will be created inside it."
            ),
        )
        sz.append(lbl, "x")
        sz.appendSpacer(4)

        self.txtParentDir = ui.dTextBox(self)
        btnPick = ui.dButton(self, Caption="...", Width=30, Height=self.txtParentDir.Height)
        btnPick.bindEvent(events.Hit, self.onPick)
        hsz = ui.dSizer("h", DefaultSpacing=4)
        hsz.append1x(self.txtParentDir)
        hsz.append(btnPick)
        sz.append(hsz, "x")

    def onPick(self, evt):
        pth = ui.getFolder(defaultPath=self.txtParentDir.Value)
        if pth:
            self.txtParentDir.Value = pth

    def onEnterPage(self, direction):
        if direction == "forward" and not self.txtParentDir.Value:
            self.txtParentDir.Value = os.path.abspath(os.getcwd())

    def onLeavePage(self, direction):
        if direction != "forward":
            return True
        app_name = self.txtAppName.Value.strip()
        parent_dir = self.txtParentDir.Value.strip()
        if not app_name or not parent_dir:
            ui.stop(_("Please enter both an app name and a parent directory."))
            return False
        target_dir = os.path.join(parent_dir, app_name)
        if os.path.exists(target_dir):
            ui.stop(
                _("'%s' already exists. Please choose a different name or location.") % target_dir
            )
            return False
        self.Wizard.appName = app_name
        self.Wizard.appDir = target_dir
        return True


class PageConnection(WizardPage):
    def createBody(self):
        self.Caption = _("Database Connection")
        sz = self.Sizer
        sz.DefaultBorder = 10
        sz.DefaultBorderLeft = sz.DefaultBorderRight = True
        sz.appendSpacer(10)

        lbl = ui.dLabel(
            self,
            Caption=_(
                "Optionally, choose a database connection for this app to use.\n"
                "You can always add or change this later."
            ),
        )
        sz.append(lbl, "x")
        sz.appendSpacer(10)

        self.ddConnection = ui.dDropdownList(self)
        self.ddConnection.bindEvent(events.Hit, self.onConnectionChoice)
        sz.append(self.ddConnection, "x")

    def onEnterPage(self, direction):
        names = list(self.Application.getConnectionNames())
        self.ddConnection.Choices = [NO_CONNECTION_LABEL] + names + [NEW_CONNECTION_LABEL]
        self.ddConnection.PositionValue = 0

    def onConnectionChoice(self, evt):
        if self.ddConnection.StringValue == NEW_CONNECTION_LABEL:
            self.createConnection()

    def createConnection(self):
        frm = EditorForm(self.Form)
        frm.bindEvent(events.Close, self.onConnectionEditorClose)
        frm.newFile()
        frm.show()

    def onConnectionEditorClose(self, evt):
        frm = evt.EventObject
        if frm.connFile:
            self.Application.addConnectFile(frm.connFile)
            names = list(self.Application.getConnectionNames())
            self.ddConnection.Choices = [NO_CONNECTION_LABEL] + names + [NEW_CONNECTION_LABEL]
            if frm.currentConn in names:
                self.ddConnection.StringValue = frm.currentConn

    def onLeavePage(self, direction):
        if direction != "forward":
            return True
        choice = self.ddConnection.StringValue
        if choice in (NO_CONNECTION_LABEL, NEW_CONNECTION_LABEL, ""):
            self.Wizard.connectionInfo = None
            return True
        ci = self.Application.dbConnectionDefs.get(choice)
        if ci is None:
            ui.stop(_("Could not find connection info for '%s'.") % choice)
            return False
        self.Wizard.connectionInfo = {
            "dbtype": ci.DbType,
            "host": ci.Host,
            "database": ci.Database,
            "user": ci.User,
            "password": ci.Password,
            "port": ci.Port,
            "name": ci.Name,
        }
        return True


class AppCreatorWizard(Wizard):
    def __init__(self, parent=None):
        super().__init__(parent=parent)
        # Non-modal: app_creator.py runs as its own standalone process, so
        # there's nothing else to protect via modality -- and modality here
        # was making the connection editor sub-window (spawned from
        # PageConnection) unresponsive, since a modal dialog disables other
        # top-level windows, including non-modal children it spawns.
        self.Modal = False
        self.Caption = _("Dabo App Creator")
        # Match the size used by the other wizards (AppWizard, QLW) -- a
        # narrower window clips the page title and controls.
        self.Size = (520, 560)
        self.appName = ""
        self.appDir = ""
        self.connectionInfo = None

    def start(self):
        self.append([PageProjectInfo, PageConnection])
        super().start()

    def finish(self):
        app_dir = create_base_app(self.appDir, self.appName, self.connectionInfo)
        ui.info(
            _(
                "Created '%s'.\n\nRun go.sh to launch it, or open it in the "
                "Class Designer to start building it out."
            )
            % app_dir,
            title=_("App Created"),
        )
        return True


if __name__ == "__main__":
    app = dApp(BasePrefKey="dabo.ide.appCreator")
    app.setAppInfo("appName", "Dabo App Creator")
    app.MainFormClass = None
    app.setup()
    wiz = AppCreatorWizard()
    wiz.start()
    # wiz is non-modal, so start() returns immediately; run the event loop
    # ourselves. It exits once the wizard window closes.
    app.start()
