import sys,types,pathlib,unittest
root=pathlib.Path(__file__).resolve().parents[1]
pkg=types.ModuleType("healthguard_controls");pkg.__path__=[str(root/"custom_components/healthguard_controls")];sys.modules["healthguard_controls"]=pkg
from healthguard_controls.protocol import parse,CycleCommand,cycle_settings_match,resume_target
def report(status,flags=0x23,rinses=3,spin=4):
    raw=bytearray(32);raw[0]=3;raw[1]=1;raw[2]=status;raw[4]=4;raw[6]=rinses<<4;raw[7]=4;raw[8]=spin;raw[13]=8;raw[25]=flags;raw[31]=4
    return parse(raw,0)
class CycleSynthetic(unittest.TestCase):
    def test_full_start(self):
        b=report(1)
        self.assertEqual(bytes(CycleCommand(b,"start").body),bytes([2,255,1,255,4,255,240,4,4,255,255,255,255,8,255,255,35,255,255,255,255,63]))
        self.assertTrue(cycle_settings_match(b,report(2)))
    def test_resume_restores_verified_rinse_loss(self):
        previous=report(2);paused=report(3,0x21,2)
        target=resume_target(paused,previous)
        cmd=CycleCommand(paused,"resume",target)
        self.assertEqual(cmd.body[4],255)
        self.assertEqual(cmd.body[16],35)
        self.assertTrue(cycle_settings_match(target,report(2)))
    def test_other_unexpected_change_blocks(self):
        with self.assertRaises(ValueError):resume_target(report(3,0x21,2,spin=3),report(2))
        with self.assertRaises(ValueError):resume_target(report(3,0x20,2),report(2))
    def test_running_start_blocked(self):
        with self.assertRaises(ValueError):CycleCommand(report(2),"start")
if __name__=="__main__":unittest.main()
