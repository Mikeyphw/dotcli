# frozen_string_literal: true
# typed: true

require 'json'
require 'sorbet-runtime'
require 'colorize'
require_relative('inventory')
require 'pathname'

module Main # rubocop:disable Style/Documentation,Metrics/ModuleLength
  @inv_managers = T.let([], T::Array[InventoryManager])

  extend T::Sig

  sig { returns(T::Boolean) }
  def self.debug?
    ARGV.include?('--debug')
  end

  def self.load_valid_jsons
    @inv_managers.clear
    directory = File.expand_path(INVENTORIES_PATH)
    puts "[DEBUG] Loading JSONs from: #{directory}".light_blue if debug?

    Dir.glob("#{directory}/*.json") do |file_path|
      puts "[DEBUG] Reading file: #{file_path}".light_blue if debug?
      content = File.read(file_path)
      data = JSON.parse(content)
      file_path = Pathname(file_path)
      inv_manager = InventoryManager.new(parsed_json: data, file_path: file_path)
      puts "[DEBUG] Parsed inventory: #{inv_manager.name}".light_blue if debug?

      @inv_managers.push(inv_manager)
    rescue JSON::ParserError => e
      puts "Invalid JSON: #{file_path} (#{e.message})".red
    end
  end

  def self.delete_inventory
    puts '🗑️ Delete Inventories'.red
    print("Enter inventory numbers to remove (space-separated), or 'all' to remove everything: ")
    inventories_ids = $stdin.gets.chomp.strip.split
    puts "[DEBUG] User input for deletion: #{inventories_ids}".light_blue if debug?

    valid_paths = T.let([], T::Array[Pathname])
    inventories_ids.each do |id|
      if id.downcase == 'all'
        valid_paths = @inv_managers.map(&:inventory_file_path).dup
        puts '[DEBUG] All inventories selected for deletion'.light_blue if debug?
        break
      end
      begin
        id = Integer(id)
        if id >= 0 && id < @inv_managers.length
          inventory = T.must(@inv_managers[id])
          valid_paths.push(inventory.inventory_file_path)
          puts "[DEBUG] Valid inventory selected: #{inventory.name}".light_blue if debug?
        end
      rescue ArgumentError
        puts "[DEBUG] Invalid inventory ID: #{id}".light_blue if debug?
        next
      end
    end
    valid_paths.each do |file_path|
      puts "[DEBUG] Attempting to delete: #{file_path}".light_blue if debug?
      if Pathname(file_path).exist?
        Pathname(file_path).delete
        puts "✘ Removed '#{file_path}'".red
      elsif debug?
        puts "[DEBUG] File not found: #{file_path}".light_blue
      end
    end
    load_valid_jsons
  end

  def self.show_inventory_page
    puts "\n📦 Inventory Manager".magenta.bold
    load_valid_jsons
    loop do
      options = T.let([], T::Array[String])
      if @inv_managers.empty?
        options.push('⚠️ Inventories list is empty.'.yellow)
      else
        @inv_managers.each_with_index do |inv_manager, i|
          options.push("[#{i}] - #{inv_manager.name}")
        end
      end
      puts "[DEBUG] Inventory options: #{options}".light_blue if debug?

      index = InventoryManager.choose_list_entry(options: options, input_phrase: '📌 Choose an option'.blue, title: '',
                                                 addition_option: true, removal_option: !@inv_managers.empty?)
      puts "[DEBUG] User selected index: #{index}".light_blue if debug?

      if index.nil?
        puts '👋 Goodbye'.blue
        return
      end
      if index == -1
        create_inventory
      elsif index == -2
        delete_inventory
      else
        selected_inv_manager = @inv_managers[index]
        puts "[DEBUG] Selected inventory: #{T.must(selected_inv_manager).name}".light_blue if debug?
        print_inventory_content(T.must(selected_inv_manager))
      end
    end
  end

  def self.create_inventory
    puts "\n🆕 Create New Inventory".blue
    name = InventoryManager.input_string(input_phrase: 'Enter the inventory name', is_number: false)
    return if name.nil?

    file_path = Pathname(INVENTORIES_PATH).join("#{name}.json")
    puts "[DEBUG] Creating inventory file at: #{file_path}".light_blue if debug?

    inv_manager = InventoryManager.new(parsed_json: {}, file_path: file_path)
    inv_manager.save_inventory
    puts "✔ Created '#{name}'"
    load_valid_jsons
  end

  sig { params(inv_manager: InventoryManager).void }
  def self.add_new_item_to_inventory(inv_manager)
    puts "\n➕ Add Item to '#{inv_manager.name}'".blue
    name = InventoryManager.input_string(input_phrase: 'Enter the item name', is_number: false)
    return if name.nil?

    quantity = InventoryManager.input_string(input_phrase: 'Enter the item quantity', is_number: true)
    return if quantity.nil?

    puts "[DEBUG] Adding item: #{name} (#{quantity})".light_blue if debug?
    action_sucess = inv_manager.add_action_run_successfuly?(item: name, quantity: quantity.to_i)
    puts "✘ Couldn't add '#{name}'".red unless action_sucess
  end

  sig { params(inv_manager: InventoryManager).void }
  def self.remove_item_from_inventory(inv_manager)
    puts "🗑️ Remove Items from '#{inv_manager.name}'".red
    print "Enter item numbers to remove (space-separated), or 'all' to remove everything: "
    valid_items = T.let([], T::Array[String])
    item_ids = $stdin.gets.chomp.strip.split
    puts "[DEBUG] User input for item removal: #{item_ids}".light_blue if debug?

    item_ids.map(&:downcase).each do |id|
      if id == 'all'
        valid_items = inv_manager.inventory.keys
        puts '[DEBUG] All items selected for removal'.light_blue if debug?
        break
      end
      begin
        id = Integer(id)
        if id >= 0 && id < inv_manager.inventory.length
          inventory = inv_manager.inventory
          item = inventory.keys[id]
          valid_items.push(T.must(item))
          puts "[DEBUG] Valid item selected: #{item}".light_blue if debug?
        end
      rescue ArgumentError
        puts "[DEBUG] Invalid item ID: #{id}".light_blue if debug?
        next
      end
    end
    valid_items.each do |x|
      puts "[DEBUG] Removing item: #{x}".light_blue if debug?
      inv_manager.action_run_successfuly?(InventoryManager::Status::ACTION_REMOVE, x)
    end
  end

  sig { params(inv_manager: InventoryManager).void }
  def self.print_inventory_content(inv_manager)
    loop do # rubocop:disable Metrics/BlockLength
      puts "\n📦 Inventory: #{inv_manager.name}".magenta.bold
      puts '─────────────────────────────'.cyan
      options = T.let([], T::Array[String])

      if inv_manager.inventory.empty?
        options.push('⚠️ This inventory is empty.'.yellow)
      else
        inv_manager.inventory.each_with_index do |(item, quantity), i|
          options.push("[#{i}] - #{item}: #{quantity} unit(s)")
        end
      end
      puts "[DEBUG] Inventory items: #{inv_manager.inventory}".light_blue if debug?

      index = InventoryManager.choose_list_entry(options: options, input_phrase: '📌 Choose an option'.blue,
                                                 title: "\nItems: ".bold, addition_option: true,
                                                 removal_option: !inv_manager.inventory.empty?)
      puts "[DEBUG] User selected item index: #{index}".light_blue if debug?

      return if index.nil?

      if index == -1
        add_new_item_to_inventory(inv_manager)
      elsif index == -2
        remove_item_from_inventory(inv_manager)
      else
        items = inv_manager.inventory.keys
        selected_item = items[index]
        puts "[DEBUG] Selected item: #{selected_item}".light_blue if debug?
        inv_manager.choose_item_action(T.must(selected_item))
      end
    end
  end

  def self.main
    puts '[DEBUG] Starting Inventory Manager'.light_blue if debug?
    InventoryManager.debug = debug?
    show_inventory_page
  end
end

if __FILE__ == $PROGRAM_NAME
  begin
    Main.main
  rescue Interrupt
    puts "\nProgram interrupted. Exiting...".yellow.bold
    exit(0)
  end
end
