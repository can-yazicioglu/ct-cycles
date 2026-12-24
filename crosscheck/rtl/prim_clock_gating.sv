// Clock gate of Ibex for a simulation in which the core never sleeps.
//
// In this configuration Ibex uses the cell once, to stop its clock while it waits for an interrupt. The
// test bench makes sure that this does not happen, so the clock can pass at all times.

module prim_clock_gating #(
  parameter bit NoFpgaGate    = 1'b0,
  parameter bit FpgaBufGlobal = 1'b1
) (
  input  logic clk_i,
  input  logic en_i,
  input  logic test_en_i,
  output logic clk_o
);

  logic unused_enables;
  assign unused_enables = en_i ^ test_en_i;

  assign clk_o = clk_i;

endmodule
