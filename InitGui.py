# MR-generators: GUI init. Registers the workbench; commands are added per generator
# as they are built (the first is sash_window).
import FreeCAD as App
import FreeCADGui as Gui


class MRGeneratorsWorkbench(Gui.Workbench):
    MenuText = "MR generators"
    ToolTip = "Parametric model-railroad generators"

    def Initialize(self):
        # Commands are registered here, one toolbar per generator. None yet.
        pass

    def GetClassName(self):
        return "Gui::PythonWorkbench"


Gui.addWorkbench(MRGeneratorsWorkbench())
