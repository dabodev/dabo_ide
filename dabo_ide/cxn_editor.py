#!/usr/bin/env python
# -*- coding: utf-8 -*-
import copy
import json
import os
import sys
from pathlib import Path

import cryptography
import dabo
from dabo import application
from dabo import db
from dabo import settings
from dabo import ui
from dabo.application import dApp
from dabo.lib import utils
from dabo.lib.connParser import createXML
from dabo.lib.connParser import importConnections
from dabo.lib.utils import ustr
from dabo.localization import _
from dabo.ui import dButton
from dabo.ui import dDropdownList
from dabo.ui import dForm
from dabo.ui import dGridSizer
from dabo.ui import dLabel
from dabo.ui import dPanel
from dabo.ui import dSizer
from dabo.ui import dTextBox

from dabo_ide import home_directory_status_bar

dabo_module = settings.get_dabo_package()


def flushValues(fnc):
    def _wrapped(self, *args, **kwargs):
        self.updtFromForm()
        return fnc(self, *args, **kwargs)

    return _wrapped


class EditorForm(dForm):
    connFile = None

    def afterSetMenuBar(self):
        self.createMenu()

    def beforeInit(self):
        self.StatusBarClass = home_directory_status_bar.HomeDirectoryStatusBar

    def afterInit(self):
        self.Size = (600, 400)
        self.newFileName = "Untitled"
        self.fileExtension = "cnxml"
        self.defDbPorts = {
            "MySQL": 3306,
            "PostgreSQL": 5432,
            "MsSQL": 1433,
            "SQLite": None,
        }
        self.connDict = {}
        self._origConnDict = {}
        self.connKeys = [
            "name",
            "host",
            "dbtype",
            "port",
            "database",
            "user",
            "password",
        ]
        self.currentConn = self._defaultConnName()
        # Make sure that they are defined as form attributes
        for ck in self.connKeys:
            setattr(self, ck, None)
        # If we're opening a cnxml file that was saved with a CryptoKey, this
        # flag will indicate that the user should be prompted.
        self._opening = False
        # all set up; now add stuff!
        self.createControls()

        # temp hack to be polymorphic with dEditor (dIDE):
        self.editor = self

    def createMenu(self):
        mb = self.MenuBar
        fm = mb.getMenu("base_file")
        fm.prepend(
            _("Open Connection File..."),
            HotKey="Ctrl+O",
            OnHit=self.onOpenFile,
            ItemID="file_open",
            help=_("Open an existing connection file"),
        )

    def onOpenFile(self, evt):
        self.openFile()

    def createControls(self):
        self._set_title()
        self.bg = dPanel(self, BackColor="LightSteelBlue")
        gbsz = dGridSizer(VGap=12, HGap=5, MaxCols=2)

        # Add the fields
        # Connection Dropdown
        cap = dLabel(self.bg, Caption=_("Connection"))
        ctl = dDropdownList(
            self.bg,
            Choices=list(self.connDict.keys()),
            RegID="connectionSelector",
            OnHit=self.onConnectionChange,
        )
        btn = dButton(self.bg, Caption=_("Edit Name"), RegID="cxnEdit", OnHit=self.onCxnEdit)
        hsz = dSizer("h")
        hsz.append(ctl)
        hsz.appendSpacer(10)
        hsz.append(btn)

        btn = dButton(
            self.bg,
            Caption=_("Delete This Connection"),
            RegID="cxnDelete",
            DynamicEnabled=self.hasMultipleConnections,
            OnHit=self.onCxnDelete,
        )
        hsz.appendSpacer(10)
        hsz.append(btn)

        gbsz.append(cap, halign="right", valign="middle")
        gbsz.append(hsz, valign="middle")

        # Backend Type
        cap = dLabel(self.bg, Caption=_("Database Type"))
        ctl = dDropdownList(
            self.bg,
            RegID="DbType",
            Choices=["MySQL", "PostgreSQL", "MsSQL", "SQLite"],
            DataSource="form",
            DataField="dbtype",
            OnHit=self.onDbTypeChanged,
        )
        gbsz.append(cap, halign="right")
        gbsz.append(ctl)
        self.dbTypeSelector = ctl

        # Host
        cap = dLabel(self.bg, Caption=_("Host"))
        ctl = dTextBox(self.bg, DataSource="form", DataField="host")
        gbsz.append(cap, halign="right")
        gbsz.append(ctl, "expand")
        self.hostText = ctl

        # Port
        cap = dLabel(self.bg, Caption=_("Port"))
        ctl = dTextBox(self.bg, DataSource="form", DataField="port")
        gbsz.append(cap, halign="right")
        gbsz.append(ctl, "expand")
        self.portText = ctl

        # Database
        cap = dLabel(self.bg, Caption=_("Database"))
        ctl = dTextBox(self.bg, DataSource="form", DataField="database")
        hsz = dSizer("h")
        self.btnDbSelect = dButton(
            self.bg,
            Caption=" ... ",
            RegID="btnDbSelect",
            Visible=False,
            OnHit=self.onDbSelect,
        )
        hsz.append1x(ctl)
        hsz.appendSpacer(2)
        hsz.append(self.btnDbSelect, 0, "x")
        gbsz.append(cap, halign="right")
        gbsz.append(hsz, "expand")
        self.dbText = ctl

        # Username
        cap = dLabel(self.bg, Caption=_("User Name"))
        ctl = dTextBox(self.bg, DataSource="form", DataField="user")
        gbsz.append(cap, halign="right")
        gbsz.append(ctl, "expand")
        self.userText = ctl

        # Password
        cap = dLabel(self.bg, Caption=_("Password"))
        ctl = dTextBox(self.bg, PasswordEntry=True, DataSource="form", DataField="password")
        gbsz.append(cap, halign="right")
        gbsz.append(ctl, "expand")
        self.pwText = ctl

        # Open Button
        btnSizer1 = dSizer("h")
        btnSizer2 = dSizer("h")
        btnTest = dButton(self.bg, RegID="btnTest", Caption=_("Test..."), OnHit=self.onTest)
        btnSave = dButton(self.bg, RegID="btnSave", Caption=_("Save"), OnHit=self.onSave)
        btnNewConn = dButton(
            self.bg,
            RegID="btnNewConn",
            Caption=_("New Connection"),
            OnHit=self.onNewConn,
        )
        btnNewFile = dButton(
            self.bg, RegID="btnNewFile", Caption=_("New File"), OnHit=self.onNewFile
        )
        btnOpen = dButton(self.bg, RegID="btnOpen", Caption=_("Open File..."), OnHit=self.onOpen)
        btnSizer1.append(btnTest, 0, border=3)
        btnSizer1.append(btnSave, 0, border=3)
        btnSizer2.append(btnNewConn, 0, border=3)
        btnSizer2.append(btnNewFile, 0, border=3)
        btnSizer2.append(btnOpen, 0, border=3)
        gbsz.setColExpand(True, 1)
        self.gridSizer = gbsz

        sz = self.bg.Sizer = dSizer("v")
        sz.append(gbsz, 0, "expand", border=20)
        sz.append(btnSizer1, 0, halign="center")
        sz.append(btnSizer2, 0, halign="center")
        self.cryptoKeyButton = dButton(self.bg, Caption=_("Set Crypto Key"), OnHit=self.onSetCrypto)
        btnSizer1.append(self.cryptoKeyButton, 0, border=3)
        self.Sizer = dSizer("h")
        self.Sizer.append(self.bg, 1, "expand", halign="center")
        self.Layout()

    def hasMultipleConnections(self):
        return len(self.connDict) > 1

    def onCxnDelete(self, evt):
        if not ui.areYouSure(
            _("Delete this connection?"),
            title=_("Confirm Deletion"),
            cancelButton=False,
        ):
            return
        cs = self.connectionSelector
        delkey = cs.StringValue
        pos = cs.PositionValue
        del self.connDict[delkey]
        cs.Choices = list(self.connDict.keys())
        cs.PositionValue = min(pos, len(self.connDict) - 1)
        self.currentConn = cs.StringValue
        self.enableControls()
        self.updtToForm()
        self.update()

    def onCxnEdit(self, evt):
        chc = self.connectionSelector.Choices
        idx = self.connectionSelector.PositionValue
        orig = chc[idx]
        new = ui.getString(
            _("Enter the name for the connection"),
            caption=_("Connection Name"),
            defaultValue=orig,
        )
        if new is not None:
            if new != orig:
                chc[idx] = new
                self.connectionSelector.Choices = chc
                # Update the connection dict, too
                oldVal = self.connDict[orig]
                self.connDict[new] = oldVal
                del self.connDict[orig]
                self.connDict[new]["name"] = new
                self.currentConn = new
                self.name = new
            self.connectionSelector.PositionValue = idx
            self._set_title()

    def onSetCrypto(self, evt):
        key = self._askForKey()
        if key:
            self.Application.CryptoKey = key
            self.updtFromForm()

    def _set_title(self):
        conn_name = Path(self.connFile).stem if self.connFile else self._defaultConnName()
        self.Caption = _(f"Dabo Connection Editor: {conn_name}")

    def _askForKey(self):
        pw = ui.getString(
            _("Enter the cryptographic password for your application"),
            caption=_("Crypto Password"),
            Width=240,
        )
        salt = ui.getString(
            _("Enter the cryptographic salt value for your application"),
            caption=_("Crypto Salt"),
            Width=240,
        )
        return (pw, salt)

    def onTest(self, evt):
        self.testConnection()

    @flushValues
    def onOpen(self, evt):
        # Now open the file
        self.openFile()

    @flushValues
    def onNewFile(self, evt):
        # See if the user wants to save changes (if any)
        if not self.confirmChanges():
            return
        self.newFile()

    @flushValues
    def onNewConn(self, evt):
        # Create the new connection
        self.newConnection()

    def onSave(self, evt):
        self.saveFile()

    @flushValues
    def onDbTypeChanged(self, evt):
        self.enableControls()
        if self.defDbPorts[self.dbtype] is None:
            self.port = ""
        else:
            self.port = self.defDbPorts[self.dbtype]
        self.update()

    def isFileBasedBackend(self, dbtype):
        return dbtype in ("SQLite",)

    def enableControls(self):
        dbt = self.dbtype
        isFileBased = self.isFileBasedBackend(dbt)
        self.hostText.Visible = not isFileBased
        self.portText.Visible = not isFileBased
        self.userText.Visible = not isFileBased
        self.pwText.Visible = not isFileBased
        self.btnDbSelect.Visible = isFileBased
        if isFileBased:
            self.dbText.setFocus()
        self.layout()

    def onDbSelect(self, evt):
        dbFile = ui.getFile()
        if dbFile:
            self.database = dbFile
        self.update()

    @flushValues
    def testConnection(self):
        # Create a connection object.
        ci = db.dConnectInfo(connInfo=self.connDict[self.currentConn])
        mb = ui.stop
        mbTitle = _("Connection Test")
        try:
            conn = ci.getConnection()
            conn.close()
            msg = _("The connection was successful!")
            mb = ui.info
        except ImportError as e:
            msg = _("Python Import Error: %s") % e
            mbTitle += _(": FAILED!")
        except Exception as e:
            msg = _("Could not connect to the database: %s") % e
            mbTitle += _(": FAILED!")
        mb(message=msg, title=mbTitle)

    def updtFromForm(self):
        """Grab the current values from the form, and update
        the connection dictionary with them.
        """
        # Make sure that changes to the current control are used.
        self.activeControlValid()
        if self.currentConn is not None:
            dd = self.connDict.get(self.currentConn, {})
            for fld in list(dd.keys()):
                val = getattr(self, fld)
                if fld == "password":
                    try:
                        origVal = self.Application.decrypt(dd[fld])
                    except ValueError:
                        # Original crypto key not available
                        origVal = None
                else:
                    origVal = dd[fld]
                if val == origVal:
                    continue
                if fld == "password":
                    dd[fld] = self.Application.encrypt(val)
                else:
                    dd[fld] = val

    def updtToForm(self):
        """Populate the current values from the connection dictionary."""
        if self.currentConn is not None:
            dd = self.connDict[self.currentConn]
            for fld in list(dd.keys()):
                val = dd[fld]
                if fld == "password":
                    try:
                        val = self.Application.decrypt(dd[fld])
                    except (ValueError, cryptography.fernet.InvalidToken):
                        # Original crypto key not available
                        if self._opening:
                            ui.callAfter(self._getCryptoKey, dd[fld])
                            continue
                        else:
                            val = ""
                setattr(self, fld, val)

    def _getCryptoKey(self, crypted):
        # Give them a chance to set the CryptoKey
        val = ""
        key = self._askForKey()
        if key:
            self.Application.CryptoKey = key
            val = self.Application.decrypt(crypted)
        setattr(self, "password", val)
        self.update()

    def _blankConnection(self):
        return dict.fromkeys(self.connKeys)

    def _defaultConnName(self):
        return "Connection_" + ustr(len(list(self.connDict.keys())) + 1)

    def newFile(self):
        self.connFile = self.newFileName
        self.currentConn = self._defaultConnName()
        self.newConnection()
        self._origConnDict = copy.deepcopy(self.connDict)
        # Set the form caption
        self._set_title()
        # Fill the controls
        self.populate()

    @flushValues
    def newConnection(self):
        # Get the current dbtype
        currDbType = None
        if (self.currentConn is not None) and (self.currentConn in self.connDict):
            currDbType = self.connDict[self.currentConn]["dbtype"]
        if not currDbType:
            currDbType = "MySQL"
        newName = self._defaultConnName()
        self.connDict[newName] = {
            "dbtype": currDbType,
            "name": newName,
            "host": "",
            "database": "",
            "user": "",
            "password": "",
            "port": self.defDbPorts[currDbType],
        }
        self.currentConn = newName
        self.connectionSelector.Choices = list(self.connDict.keys())
        self.populate()

    @flushValues
    def saveFile(self):
        if self._origConnDict != self.connDict:
            self.writeChanges()
            self._origConnDict = copy.deepcopy(self.connDict)

    def onConnectionChange(self, evt):
        newConn = self.connectionSelector.StringValue
        if newConn != self.currentConn:
            # Update the values
            self.updtFromForm()
            self.currentConn = newConn
            self.populate()

    def setFieldVal(self, fld, val):
        """This will get called when the control detects a changed value. We
        need to update the current dict with the new value.
        """
        try:
            dd = self.connDict[self.currentConn]
            if fld == "password":
                if val != self.Application.decrypt(dd["password"]):
                    dd[fld] = self.Application.encrypt(val)
            else:
                dd[fld] = val
        except Exception as e:
            print(_("Can't update:"), e)

    def populate(self):
        self.updtToForm()
        self.update()
        conn = self.currentConn
        cs = self.connectionSelector
        if conn not in cs.Choices:
            cs.Choices.append(conn)
        self.connectionSelector.Value = conn

    @flushValues
    def openFile(self, connFile=None):
        # See if the user wants to save changes (if any)
        if not self.confirmChanges():
            return
        self.connFile = Path(connFile)
        # Read in the connection def file
        if self.connFile:
            # Make sure that the passed file exists!
            if not self.connFile.exists():
                dabo_module.log_error(_(f"The connection file '{self.connFile}' does not exist."))
                self.connFile = None

        if self.connFile is None:
            f = ui.getFile(
                self.fileExtension,
                message=_("Select a file..."),
                defaultPath=Path().cwd(),
            )
            if f is not None:
                self.connFile = f

        if self.connFile is not None:
            self.connFile = ustr(self.connFile)
            # Read the XML into a local dictionary
            self.connDict = importConnections(self.connFile)
            # Save a copy for comparison
            self._origConnDict = copy.deepcopy(self.connDict)
            # Populate the connection names
            self.connectionSelector.Choices = list(self.connDict.keys())
            # Set the current connection
            self.currentConn = list(self.connDict.keys())[0]
            # Set the form caption
            self._set_title()
            # Fill the controls
            self._opening = True
            self.populate()
            self._opening = False
            # Show/hide controls as needed
            self.enableControls()
            self.layout()
            return True
        else:
            return False

    @flushValues
    def confirmChanges(self):
        if self._origConnDict != self.connDict:
            # Could be relative path differences
            self.relPaths(list(self.connDict.values()))
        if self._origConnDict != self.connDict:
            response = ui.areYouSure(_("Do you wish to save your changes?"), cancelButton=True)
            if response is None:
                return False
            elif response:
                self.writeChanges()
        return True

    def writeChanges(self):
        if self.connFile == self.newFileName:
            # Ask for a file name
            pth = ui.getSaveAs(message=_("Save File As..."), wildcard=self.fileExtension)
            if pth is None:
                return
            else:
                pth = Path(pth)
                pthName = pth.stem
                pthExt = pth.suffix.replace(".", "")
                if not pthExt == self.fileExtension:
                    # Add the extension
                    pth = Path(f"{pthName}.{self.fileExtension}")
                self.connFile = pth
        self.connFile = Path(self.connFile)
        # Get the values from the connDict, and adjust any pathing to be relative
        vals = self.relPaths(list(self.connDict.values()))
        v0 = vals[0]
        if self.isFileBasedBackend(v0["dbtype"]):
            # Previous values from the form might still be in the dict.
            # Blank them out, as they are not valid for file-based backends.
            v0["host"] = v0["user"] = v0["password"] = v0["port"] = ""
        xml = createXML(vals, encoding="utf-8")
        self.connFile.write_text(xml)
        with open(self.connFile, "w") as ff:
            ff.write(xml)
        # Write to JSON
        self.json_file = self.connFile.with_suffix(".json")
        self.json_file.write_text(json.dumps(vals))
        ui.callAfter(self.bringToFront)

    def relPaths(self, vals):
        for val in vals:
            if self.isFileBasedBackend(val["dbtype"]):
                db = val["database"]
                if os.path.exists(db):
                    val["database"] = utils.relativePath(db, self.Application.HomeDirectory)
        return vals


def run_editor(filepaths=None):
    app = dApp(ignoreScriptDir=True)
    app.BasePrefKey = "CxnEditor"
    app.MainFormClass = None
    app.setup()

    if not filepaths:
        # The form can either edit a new file, or the user can open the file
        # from the form
        frm = EditorForm()
        frm.newFile()
        frm.show()
    else:
        for pth in filepaths:
            frm = EditorForm()
            frm.openFile(pth)
            if frm.connFile:
                frm.show()
            else:
                frm.close()

    app.start()


def main():
    """Entry point for the `cxn-editor` command."""
    run_editor(filepaths=sys.argv[1:])


if __name__ == "__main__":
    main()
