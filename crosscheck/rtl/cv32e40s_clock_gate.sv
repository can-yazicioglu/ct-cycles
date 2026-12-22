// Clock gate of CV32E40S for a simulation in which the core never sleeps.
//
// The core expects this cell from its user. It has two uses. One stops the clock while the core
// waits for an interrupt. The test bench makes sure that this does not happen. The other one loads
// the hardened control registers only when they are written. build.py turns that condition into an
// enable of the registers, so the clock can pass at all times.

module cv32e40s_clock_gate #(
  parameter LIB = 0
) (
  input  logic clk_i,
  input  logic en_i,
  input  logic scan_cg_en_i,
  output logic clk_o
);

  logic unused_enables;
  assign unused_enables = en_i ^ scan_cg_en_i;

  assign clk_o = clk_i;

endmodule
